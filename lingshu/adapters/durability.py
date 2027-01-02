"""Cross-process locking, atomic temp->fsync->replace, and honest platform durability probes."""
from __future__ import annotations
import ctypes
import hashlib
import os
import pathlib
import platform
import stat
import tempfile
import threading
import time
from weakref import WeakValueDictionary

if os.name == "nt":
    import ctypes.wintypes as wt
    import msvcrt
else:
    import fcntl

_PROCESS_LOCKS_GUARD = threading.Lock()
_PROCESS_LOCKS: WeakValueDictionary[str, threading.RLock] = WeakValueDictionary()


class LockBusyError(RuntimeError):
    """Raised when the cross-process write lock cannot be acquired within timeout."""


class DurabilityUnsupportedError(RuntimeError):
    """Raised when strict/power durability is requested without verified platform support."""


def _thread_lock_for(path_str: str) -> threading.RLock:
    """功能名：复用进程内路径锁。
    适用条件：同一路径由多个调用者打开。
    子功能：在保护锁内查找或创建可重入锁，由各实例持有强引用，最后一个实例释放后允许回收。
    不适用条件：不代替系统文件锁。
    """
    with _PROCESS_LOCKS_GUARD:
        lk = _PROCESS_LOCKS.get(path_str)
        if lk is None:
            lk = threading.RLock()
            _PROCESS_LOCKS[path_str] = lk
        return lk


def check_directory(path: pathlib.Path, *, missing_ok=False) -> None:
    """功能名：检查目录类型。
    适用条件：受信本机的专用目录。
    子功能：检查目录并拒绝重定向。
    不适用条件：不递归认证父目录。
    """
    try:
        info = path.lstat()
    except FileNotFoundError:
        if missing_ok:
            return
        raise
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("unsafe storage directory")


def check_local_file(path: pathlib.Path) -> None:
    """功能名：检查普通文件。
    适用条件：账本和锁文件的叶路径。
    子功能：核对父目录、文件类型和链接计数。
    不适用条件：不验证正文摘要。
    """
    check_directory(path.parent)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise OSError("unsafe storage file")


def _open_local(path, flags):
    """功能名：打开受控本地文件。
    适用条件：指定路径与文件标志。
    子功能：复核叶文件并取得文件描述符。
    不适用条件：不处理远程认证。
    """
    check_local_file(path)
    fd = os.open(str(path), flags | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        opened = os.fstat(fd)
        if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                or not os.path.samestat(opened, path.lstat())):
            raise OSError("storage file changed")
        return fd
    except BaseException:
        os.close(fd)
        raise


def _write_all(fd: int, data: bytes) -> None:
    """功能名：向指定文件完整写入缓冲区。
    适用条件：调用方持有可写描述符并负责排除并发写入。
    子功能：按每次实际写入的字节数推进，写入没有进展时报告错误。
    不适用条件：不重新写入已完成部分，不负责同步、回滚或关闭描述符。
    """
    remaining = memoryview(data)
    while remaining:
        written = os.write(fd, remaining)
        if written <= 0:
            raise OSError("incomplete local write")
        remaining = remaining[written:]


class ExclusiveFileLock:
    """Persistent non-deleted lock file guarded by both in-process RLock and OS file lock."""

    def __init__(self, lock_path: pathlib.Path, *, timeout_s: float = 5.0, local_lock=None):
        """功能名：绑定文件锁路径。
        适用条件：专用锁文件路径。
        子功能：记录超时和进程内锁。
        不适用条件：不在构造时抢占锁。
        """
        self._path = pathlib.Path(lock_path).absolute()
        self._timeout_s = float(timeout_s)
        self._tlock = local_lock if local_lock is not None else _thread_lock_for(str(self._path))
        self._fd: int | None = None
        self._depth = 0
        self.authorize = None

    def __enter__(self):
        """功能名：进入文件临界区。
        适用条件：当前文件库的一次读写。
        子功能：申请进程内锁与操作系统文件锁。
        不适用条件：不承诺跨机互斥。
        """
        acquired = self._tlock.acquire(timeout=self._timeout_s)
        if not acquired:
            raise LockBusyError("LOCK_BUSY")
        if self._depth > 0:
            self._depth += 1
            return self
        # Never delete, rename, or truncate the lock file; open O_CREAT|O_RDWR and lock byte 0.
        try:
            if self.authorize is None:
                self._path.parent.mkdir(parents=True, exist_ok=True)
            fd = _open_local(self._path, os.O_CREAT | os.O_RDWR)
        except OSError as exc:
            self._tlock.release()
            raise LockBusyError("LOCK_UNAVAILABLE") from exc
        deadline = time.monotonic() + self._timeout_s
        while True:
            try:
                if os.name == "nt":
                    os.lseek(fd, 0, os.SEEK_SET)
                    # Ensure at least 1 byte exists for msvcrt.locking without truncating existing file
                    if os.fstat(fd).st_size == 0:
                        _write_all(fd, b"0")
                        os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self._fd = fd
                self._depth = 1
                break
            except OSError:
                if time.monotonic() >= deadline:
                    os.close(fd)
                    self._tlock.release()
                    raise LockBusyError("LOCK_BUSY")
                time.sleep(0.01)
        try:
            if self.authorize is not None:
                self.authorize()
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, exc_type, exc_val, exc_tb):
        """功能名：离开文件临界区。
        适用条件：已经取得锁。
        子功能：按嵌套深度解锁并释放句柄。
        不适用条件：不删除锁文件。
        """
        try:
            self._depth -= 1
            if self._depth == 0 and self._fd is not None:
                try:
                    if os.name == "nt":
                        os.lseek(self._fd, 0, os.SEEK_SET)
                        msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(self._fd, fcntl.LOCK_UN)
                finally:
                    os.close(self._fd)
                    self._fd = None
        finally:
            self._tlock.release()


def fsync_dir(dir_path: pathlib.Path) -> None:
    """功能名：请求同步目录元数据。
    适用条件：给定已存在的目录，当前平台支持相应操作。
    子功能：Windows 以目录句柄刷新，其他平台通过文件描述符同步，结束时释放资源。
    不适用条件：系统拒绝或不支持时抛出错误，不保证硬件已经持久保存。
    """
    d = pathlib.Path(dir_path)
    if not d.is_dir():
        raise OSError("not a directory: " + str(d))
    if os.name == "nt":
        GENERIC_READ = 0x80000000
        GENERIC_WRITE = 0x40000000
        FILE_SHARE_ALL = 1 | 2 | 4
        OPEN_EXISTING = 3
        FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_void_p]
        k32.CreateFileW.restype = wt.HANDLE
        k32.FlushFileBuffers.argtypes = [wt.HANDLE]
        k32.FlushFileBuffers.restype = wt.BOOL
        k32.CloseHandle.argtypes = [wt.HANDLE]
        k32.CloseHandle.restype = wt.BOOL
        handle = k32.CreateFileW(
            str(d), GENERIC_READ | GENERIC_WRITE, FILE_SHARE_ALL, None,
            OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, None,
        )
        if handle == INVALID_HANDLE_VALUE:
            err = ctypes.get_last_error()
            raise OSError(err, f"CreateFileW directory failed: {err}")
        try:
            if not k32.FlushFileBuffers(handle):
                err = ctypes.get_last_error()
                raise OSError(err, f"FlushFileBuffers directory failed: {err}")
        finally:
            k32.CloseHandle(handle)
    else:
        fd = os.open(str(d), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _check_drive_fixed(dir_path: pathlib.Path) -> tuple[bool, str]:
    """功能名：查询 Windows 目标卷类型。
    适用条件：耐久性试验已选定目录。
    子功能：定位卷并核对固定磁盘类型，其他平台交给后续实测试验。
    不适用条件：非 Windows 返回的标记不代表已检查设备类型。
    """
    if os.name != "nt":
        return True, "posix"
    DRIVE_FIXED = 3
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetVolumePathNameW.argtypes = [wt.LPCWSTR, wt.LPWSTR, wt.DWORD]
    k32.GetVolumePathNameW.restype = wt.BOOL
    k32.GetDriveTypeW.argtypes = [wt.LPCWSTR]
    k32.GetDriveTypeW.restype = wt.UINT
    buf = ctypes.create_unicode_buffer(1024)
    if not k32.GetVolumePathNameW(str(dir_path.resolve()), buf, 1024):
        return False, "unknown_volume"
    dtype = k32.GetDriveTypeW(buf.value)
    if dtype != DRIVE_FIXED:
        return False, f"non_fixed_drive:{dtype}"
    return True, buf.value


def ensure_dir_durable(dir_path: pathlib.Path, *, durable: bool) -> None:
    """功能名：准备写入目录。
    适用条件：宿主指定路径并决定是否要求同步。
    子功能：按需创建和核对目录，要求同步时刷新当前目录及新目录的直接父级。
    不适用条件：不递归同步全部新建祖先。
    """
    d = pathlib.Path(dir_path)
    created = not d.exists()
    d.mkdir(parents=True, exist_ok=True)
    check_directory(d)
    if durable:
        fsync_dir(d)
        if created and d.parent != d:
            fsync_dir(d.parent)


def atomic_write_text(path: pathlib.Path, content: str, *, durable: bool, fault_hook=None, stage_prefix: str = "write") -> None:
    """功能名：在同一目录替换文本文件。
    适用条件：写入者已决定内容、目标和同步要求。
    子功能：先写临时文件并按需同步，遇权限占用有限重试，替换后按需同步目录，收尾时尝试清理临时文件。
    不适用条件：替换后的报错并不表明旧文件仍在，不保证多文件事务。
    """
    target = pathlib.Path(path)
    ensure_dir_durable(target.parent, durable=durable)
    fd, tmp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    tmp_path = pathlib.Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
            f.flush()
            if fault_hook is not None:
                fault_hook(f"{stage_prefix}:after_write_before_fsync", tmp_path)
            if durable:
                os.fsync(f.fileno())
        if fault_hook is not None:
            fault_hook(f"{stage_prefix}:before_replace", tmp_path)
        for attempt in range(30):
            try:
                os.replace(str(tmp_path), str(target))
                break
            except PermissionError:
                if attempt == 29:
                    raise
                time.sleep(0.01 * (attempt + 1))
        if durable:
            fsync_dir(target.parent)
        if fault_hook is not None:
            fault_hook(f"{stage_prefix}:after_replace", target)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def append_line_durable(path: pathlib.Path, line: str, *, durable: bool, fault_hook=None) -> None:
    """功能名：追加一段审计文本。
    适用条件：调用者负责串行写入并提供完整文本及所需换行。
    子功能：逐段补齐未写字节，关闭描述符，按要求同步文件和目录。
    不适用条件：中断会向上报告，不能撤销已经写入的前缀或自行重放整行。
    """
    target = pathlib.Path(path)
    ensure_dir_durable(target.parent, durable=durable)
    data = line.encode("utf-8")
    if fault_hook is not None:
        fault_hook("audit:before_append", target)
    fd = _open_local(target, os.O_CREAT | os.O_WRONLY | os.O_APPEND)
    try:
        _write_all(fd, data)
        if durable:
            os.fsync(fd)
    finally:
        os.close(fd)
    if durable:
        fsync_dir(target.parent)


def probe_platform_durability(root_dir: pathlib.Path, *, dir_sync_fn=fsync_dir, drive_check_fn=_check_drive_fixed) -> dict:
    """功能名：判断当前目录能否完成指定同步试验。
    适用条件：明确选择本地试验目录，允许创建锁和临时子目录。
    子功能：先核对卷，再加锁运行独立读写试验，失败报告原因类别。
    不适用条件：结果不能跨启动复用，未测试真实掉电。
    """
    try:
        root = pathlib.Path(root_dir).resolve()
        root.mkdir(parents=True, exist_ok=True)
        fixed_ok, volume_id = drive_check_fn(root)
        if not fixed_ok:
            return {"supported": False, "reason": volume_id, "root": str(root), "os": platform.platform()}
        with ExclusiveFileLock(root / "locks/probe.lock", timeout_s=5.0):
            # Never adopt or sweep a pre-existing directory in a caller's store.
            with tempfile.TemporaryDirectory(prefix="_durability_probe-", dir=root) as private:
                result = _probe_durability_body(root, pathlib.Path(private), volume_id, dir_sync_fn)
            dir_sync_fn(root)
            return result
    except Exception as exc:
        return {"supported": False, "reason": f"probe_error:{type(exc).__name__}", "root": str(root_dir), "os": platform.platform()}


def _probe_durability_body(root: pathlib.Path, probe_dir: pathlib.Path, volume_id: str, dir_sync_fn) -> dict:
    """功能名：试验替换和追加后的实际读回。
    适用条件：持有试验锁，给定专属临时目录和目录同步函数。
    子功能：顺序写入、同步、替换、追加和再读，两行均相同才返回支持。
    不适用条件：不检查其他路径、设备或未执行的故障场景。
    """
    try:
        dir_sync_fn(root)
        dir_sync_fn(probe_dir)
        tmp = probe_dir / "probe.tmp"
        final = probe_dir / "probe.txt"
        payload = "probe-line-1\n"
        fd = _open_local(tmp, os.O_CREAT | os.O_WRONLY | os.O_EXCL)
        try:
            _write_all(fd, payload.encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(str(tmp), str(final))
        dir_sync_fn(probe_dir)
        fd2 = _open_local(final, os.O_WRONLY | os.O_APPEND)
        try:
            _write_all(fd2, b"probe-line-2\n")
            os.fsync(fd2)
        finally:
            os.close(fd2)
        dir_sync_fn(probe_dir)
        readback = final.read_text(encoding="utf-8")
        if readback != "probe-line-1\nprobe-line-2\n":
            return {"supported": False, "reason": "readback_mismatch", "root": str(root), "os": platform.platform()}
        final.unlink()
        return {
            "supported": True,
            "volume_id": hashlib.sha256(volume_id.encode("utf-8")).hexdigest()[:16],
            "os": platform.system(),
            "probe_version": 1,
            "checked_at": int(time.time()),
        }
    except Exception as exc:
        return {"supported": False, "reason": f"probe_error:{type(exc).__name__}", "root": str(root), "os": platform.platform()}
