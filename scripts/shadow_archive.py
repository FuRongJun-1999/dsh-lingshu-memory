"""仅供离线迁入和历史回归。只接受本地 Git 已有的固定提交，运行时不联网。"""

from contextlib import contextmanager
from hashlib import sha256
import io
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PIN = "823efd2bd1783814469f0f223b1eb9eb9862acc8"
DIGEST = "9c0088d3b99a4ce64a05829ff316c2501a69cf9e66e4df5bdfbcbb467cd700ae"


def checked_members(archive):
    """功能名：校验冻结源码。适用条件：从历史提交导出的 ZIP。
    子功能：绑定每个文件名和完整字节，核对完成前不落盘。
    不适用条件：任意分支、缺失文件、用户传入的代码包。
    """
    digest = sha256()
    names = sorted(name for name in archive.namelist() if not name.endswith("/"))
    for name in names:
        digest.update(name.encode() + b"\0" + sha256(archive.read(name)).digest())
    if digest.hexdigest() != DIGEST:
        raise ValueError("冻结源码校验失败，未启动旧工具。")
    return names


@contextmanager
def snapshot():
    """功能名：恢复固定的历史对照。适用条件：受信任的工程仓库完整克隆。
    子功能：不跟随替换对象，验证归档后仅解出普通文件，退出时回收独立目录。
    不适用条件：启动服务、导入用户插件、自动拉取或读取旧库。
    """
    try:
        raw = subprocess.check_output(
            ["git", "--no-replace-objects", "--no-lazy-fetch", "archive", "--format=zip", PIN],
            cwd=ROOT, stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError("需要包含冻结提交的完整克隆与 Git 2.45+，见 docs/SINGLE_JOURNAL.md。") from exc
    with TemporaryDirectory(prefix="ls-history-") as folder:
        base = Path(folder)
        with ZipFile(io.BytesIO(raw)) as archive:
            for name in checked_members(archive):
                dest = base / name
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(archive.read(name))
        yield base
