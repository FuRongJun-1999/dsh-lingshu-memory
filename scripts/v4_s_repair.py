"""S1.06 本地隔离回放。使用同批发行字节，用离线替身取代仅发布后才存在的 GitHub 同版本接口。"""
from __future__ import annotations

import argparse
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lingshu.adapters.assistant import _linked, inspect
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from scripts.v11_client import client, options
from scripts.v11_codex import application, current, responder
from scripts.v4_feedback_cases import Checks
from scripts.v4_qa import sandbox


SIMULATE = r"""
$ErrorActionPreference='Stop'
$f=$env:LINGSHU_RESTORE_FILE
$body=([IO.File]::ReadAllText($f,[Text.Encoding]::UTF8) -split [char]10,6)[5]
$prefix=$body.Substring(0,$body.LastIndexOf("do {"))
. ([ScriptBlock]::Create($prefix))
function Read-LingshuRelease {
    if ($scenario -eq 'offline') {throw 'offline'}
    $url="https://github.com/$repo/releases/download/v$version/$name.zip"
    if ($scenario -eq 'origin') {$url="https://example.invalid/test.zip"}
    $pin='sha256:' + (Get-FileHash -LiteralPath $env:ARCHIVE -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($scenario -eq 'digest') { $pin='sha256:' + '0'*64 }
    $asset=@{name="$name.zip";browser_download_url=$url;digest=$pin}
    return @{tag_name="v$version";draft=$false;assets=@($asset)}
}
function Receive-LingshuArchive([string]$url,[string]$target) {
    if ($scenario -eq 'cancel') { throw 'cancel' }
    if ($scenario -eq 'interrupted') { [IO.File]::WriteAllBytes($target,[byte[]](1,2,3));return }
    [IO.File]::Copy($env:ARCHIVE,$target)
}
$reference=$source
foreach ($scenario in @('offline','origin','interrupted','cancel','digest','build','good')) {
    $source=$reference
    if ($scenario -eq 'build') { $source='0000' }
    try {
        $result=Install-LingshuCopy
    } catch {
        if ($scenario -eq 'good' -or $_.Exception.Message -notin @('offline','release','digest','cancel','build')) {
            Write-Output $problem
            throw
        }
        if ($scenario -eq 'build' -and $_.Exception.Message -ne 'build') {throw}
        foreach($hostFile in @($env:DSH_CONFIG, $env:CODEX_CONFIG)){
            if (-not [IO.File]::ReadAllText($hostFile).Contains('待恢复')) {throw 'partial'}
        }
        Write-Output ('blocked ' + $scenario)
        continue
    }
    if ($scenario -ne 'good' -or -not [IO.File]::Exists($result)) {throw 'unexpected result'}
    [IO.File]::WriteAllText($env:RESULT,$result)
}
"""


def command(target, env, *args):
    """功能名：运行一个隔离程序。适用条件：仅限由本次源码构建的临时副本。
    子功能：无窗口、限时、保留错误。不适用条件：不运行来自反馈包的程序。
    """
    return subprocess.run([target, *args], env=env, cwd=env["TEMP"], capture_output=True, timeout=100,
                          creationflags=subprocess.CREATE_NO_WINDOW)


def damaged(folder, env):
    """功能名：构造安装异常。适用条件：专用解压副本。
    子功能：移走接入资源，分别验证多件、混装、登记多件和启动阻断。不适用条件：不改用户目录。
    """
    gui, service = folder / "灵枢.exe", folder / "lingshu-mcp.exe"
    manifest = folder / "_internal/bundle.json"
    original = manifest.read_bytes()
    data = json.loads(original)
    assert command(gui, env, "--self-test").returncode == 0
    assert command(service, env, "--version").returncode == 0
    extra = folder / "_internal/lingshu/adapters/earlier.mjs"
    extra.write_text("// inert", "utf8")
    assert command(service, env, "--version").returncode == 12
    data["files"][extra.relative_to(folder).as_posix()] = sha256(extra.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(data), "utf8")
    assert command(gui, env, "--self-test").returncode == 12
    safe = folder.parent / extra.name
    extra.rename(safe)
    manifest.write_bytes(original)
    adapter = folder / "_internal/lingshu/adapters/dsh_chat.mjs"
    adapter.rename(folder.parent / adapter.name)
    assert command(service, env, "--version").returncode == 12
    adapter.write_bytes(safe.read_bytes())
    data = json.loads(original)
    data["files"][adapter.relative_to(folder).as_posix()] = sha256(adapter.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(data), "utf8")
    assert command(service, env, "--version").returncode == 12
    adapter.rename(folder.parent / "changed.mjs")
    manifest.write_bytes(original)
    assert command(gui, env, "--self-test").returncode == 12
    print("PASS clean GUI+service, extra, registered extra, missing DSH adapter, substituted DSH adapter")


def prepare(home, folder, root):
    """功能名：保存两份受管入口。适用条件：刚创建的隔离助手。
    子功能：加入保留标记和固定的服务路径。不适用条件：不读取本机已有设置。
    """
    files = {}
    for host, leaf, args in [
        ("dsh", "cordis.patch.yml", ["--dsh-adapter", (folder / "_internal/lingshu/adapters/dsh_chat.mjs").as_uri()]),
        ("codex", "config.toml", ["--codex"]),
    ]:
        path = home / ("." + host) / leaf
        path.parent.mkdir()
        entry = dict(command=str(folder / "lingshu-mcp.exe"), args=args+["--instance", str(root)])
        raw = inspect(host, "# 原助手设置保留\n" if host == "codex" else '[]\n')
        path.write_bytes(raw.insert(host, _linked(entry, path)).encode())
        files[host] = path
    return files


def snapshot(folder):
    """功能名：比对全部原件。适用条件：本地临时测试目录。
    子功能：记录相对名和文件摘要。不适用条件：不读取或保存真实记忆正文。
    """
    return {p.relative_to(folder).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file()}


def decline_prompt(home, folder, env):
    """功能名：从缺件的 GUI 入口实际取消恢复。适用条件：Windows 本次验收的原包副本。
    子功能：仅核对自建进程中匹配版本、问题和保留说明的提示，按否退出。不适用条件：不操作现有窗口、接管桌面输入或自动同意联网。
    """
    import ctypes
    from ctypes import wintypes
    from time import monotonic, sleep

    import win32con
    import win32gui
    import win32process

    from lingshu.desktop import TITLE

    assert folder.resolve().is_relative_to(home.resolve()) and Path(env["LOCALAPPDATA"]) == home
    receive = ctypes.windll.user32.SendMessageTimeoutW
    receive.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                        wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t))
    receive.restype = ctypes.c_ssize_t
    info = subprocess.STARTUPINFO()
    info.dwFlags = subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = win32con.SW_HIDE
    proc = subprocess.Popen([str(folder / "灵枢.exe")], cwd=folder, env=env, startupinfo=info)
    try:
        stop = monotonic()+15
        while proc.poll() is None and monotonic()<stop:
            top = []
            win32gui.EnumWindows(lambda w, rows: rows.append(w) or True, top)
            for window in top:
                if (win32process.GetWindowThreadProcessId(window)[1] != proc.pid
                        or win32gui.GetClassName(window) != "#32770" or win32gui.GetWindowText(window) != TITLE):
                    continue
                children = []
                win32gui.EnumChildWindows(window, lambda w, rows: rows.append(w) or True, children)
                for control in children:
                    if win32gui.GetClassName(control) != "Static":
                        continue
                    buf = ctypes.create_unicode_buffer(1200)
                    got = ctypes.c_size_t()
                    receive(control, win32con.WM_GETTEXT, len(buf), ctypes.addressof(buf), 2, 800, ctypes.byref(got))
                    if "是否恢复完整程序" not in buf.value:
                        continue
                    assert "缺失" in buf.value and "原程序和资料均保留" in buf.value
                    button = win32gui.GetDlgItem(window, win32con.IDNO)
                    assert win32process.GetWindowThreadProcessId(button)[1] == proc.pid
                    win32gui.PostMessage(button, win32con.BM_CLICK, 0, 0)
                    assert proc.wait(timeout=12)==12
                    assert not (home / "Lingshu-Recovered").exists()
                    print("PASS Windows damage warning, declined in the original application, no recovery started")
                    return
            sleep(0.05)
        raise AssertionError("未在隔离程序里找到恢复提示")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=12)


def exercise(args, home):
    """功能名：完整恢复后用两端复核。适用条件：同一候选压缩包及两份可执行宿主。
    子功能：先建历史人物计划和待批，再核对全部原件、连接与真实七工具。不适用条件：不以离线替身代替正式发布后的网络验证。
    """
    env = sandbox(home)
    root = home / "Lingshu/default"
    owner = Persona(open_instance(root, create=True))
    with ZipFile(args.zip) as z:
        z.extractall(home / "待恢复")
    folder = home / "待恢复" / args.zip.stem
    opts = options([args.node, args.dsh, folder])
    with client(opts, root) as send:
        case = Checks(owner, send)
        task = case.task("回放排版", next="检查图例")
        case.send("update_memory", operation="rename", target=task, name="回放校稿")
        case.send("remember", part="person", name="青梅", caption="合成")
        case.note("回放约定", area="common")
        owner.switch("ask", 1)
        case.send("remember", title="待核对", content="尚未通过")
        assert len(case.read(kind="history", target=task)["revisions"]) == 2
    files = prepare(home, folder, root)
    damaged(folder, env)
    before, journals = snapshot(folder), snapshot(root)
    settings = {k:p.read_bytes() for k,p in files.items()}
    decline_prompt(home, folder, env)
    assert snapshot(folder) == before and snapshot(root) == journals
    assert {k:p.read_bytes() for k,p in files.items()} == settings
    originals = {k: inspect(k, p.read_text("utf8")).base for k,p in files.items()}
    info = home / "result.txt"
    env.update(LINGSHU_RESTORE_FILE=str(folder / "恢复完整程序.cmd"), ARCHIVE=str(args.zip), RESULT=str(info),
               DSH_CONFIG=str(files["dsh"]), CODEX_CONFIG=str(files["codex"]))
    system = Path(env["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    value = command(system, env, "-NoProfile", "-NonInteractive", "-EncodedCommand",
                    base64.b64encode(SIMULATE.encode("utf-16-le")).decode())
    print(value.stdout.decode("gbk", "replace")[-500:], flush=True)
    assert value.returncode == 0 and value.stdout.count(b"blocked ") == 6, value.stderr.decode("gbk", "replace")[-1000:]
    restored = Path(info.read_text("utf8")).parent
    assert not restored.is_relative_to(folder) and snapshot(root) == journals and snapshot(folder) == before
    for key, path in files.items():
        doc = inspect(key, path.read_text("utf8"))
        assert doc.base == originals[key] and doc.managed and Path(doc.entry["command"]).parent == restored
    opts = options([args.node, args.dsh, restored])
    assert owner.dashboard()["pending"][0]["data"]["title"] == "待核对"
    with client(opts, root, entry=inspect("dsh", files["dsh"].read_text("utf8")).entry) as send:
        assert send("memory_status")["mode"] == "ask" and "回放约定" in str(send("recall", query="回放约定"))
        assert len(send("recall", kind="history", target=task)["revisions"]) == 2
        print("PASS DSH 7, old history, shared note and original mode", flush=True)
    with responder() as host, application(home, args.codex, host) as (invoke, _):
        tid = current(home, invoke)
        for tool, arguments, token in (("memory_status", {}, "ask"), ("recall", {"query":"回放约定"}, "回放约定")):
            row = invoke("mcpServer/tool/call", threadId=tid, server="lingshu", tool=tool, arguments=arguments)
            assert not row.get("isError") and token in str(json.loads(row["content"][0]["text"])), row
    print("PASS Codex 7, shared note and original mode. Unmodified program files and data before reopen",
          len(before), len(journals))


def main():
    """功能名：启动隔离恢复联验。适用条件：Windows 可信同批程序和 CPU 限制。
    子功能：新建临时目录并顺序驱动。不适用条件：不接受真实用户资料或模型配置。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("需要 CPU 模式和断言")
    parser = argparse.ArgumentParser()
    for key in ("zip", "node", "dsh", "codex"):
        parser.add_argument("--"+key, required=True, type=Path)
    with TemporaryDirectory(prefix="repair-s-") as folder:
        exercise(parser.parse_args(), Path(folder))


if __name__ == "__main__":
    main()
