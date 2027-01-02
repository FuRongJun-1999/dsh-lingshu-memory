"""隔离验收的 CPU 浏览器与最小子进程环境。"""

from contextlib import contextmanager
import json
import os
import subprocess
from pathlib import Path

CPU_BROWSER = [
    "--disable-gpu", "--disable-gpu-compositing", "--disable-gpu-rasterization",
    "--disable-accelerated-video-decode", "--disable-accelerated-video-encode",
    "--disable-webgl", "--disable-webgpu", "--disable-software-rasterizer",
    "--disable-features=Vulkan,WebGPU", "--disable-background-networking",
]
CPU_ENV = dict(CUDA_VISIBLE_DEVICES="-1", NVIDIA_VISIBLE_DEVICES="void", GGML_VK_VISIBLE_DEVICES="-1",
               ROCR_VISIBLE_DEVICES="-1", HIP_VISIBLE_DEVICES="-1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")


def sandbox(folder):
    """功能名：隔离测试宿主。适用条件：Windows 临时目录。
    子功能：只留系统命令、临时资料路径与 CPU 限制。不适用条件：不改用户环境或携带登录信息。
    """
    env = {k: v for k, v in os.environ.items() if k.upper() in
           {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PATHEXT", "COMSPEC"}}
    path = str(folder)
    env.update(PATH=str(Path(env["SYSTEMROOT"]) / "System32"), TEMP=path, TMP=path, HOME=path,
               USERPROFILE=path, LOCALAPPDATA=path, APPDATA=path, DSH_HOME=str(Path(path) / ".dsh"),
               CODEX_HOME=str(Path(path) / ".codex"), **CPU_ENV)
    return env


def dsh_env(folder, node, port):
    """功能名：准备单次 DSH 环境。适用条件：隔离宿主与本次脚本应答器。
    子功能：新建空白主目录，限制 Node 出站 TCP 只到本次回环端口。不适用条件：不连接模型、日常配置或遥测。
    """
    env = sandbox(folder)
    home = folder / "sandbox"
    home.mkdir()
    guard = folder / "only-fixture.cjs"
    guard.write_text("""
const {Socket} = require('node:net');
const connect = Socket.prototype.connect;
Socket.prototype.connect = function (...args) {
  const first = Array.isArray(args[0]) ? args[0][0] : args[0];
  const opts = typeof first === 'object' ? first : {port:first, host:args[1]};
  const pipe = typeof opts.path === 'string' && opts.port == null;
  if (!pipe && !(opts.host === '127.0.0.1' && Number(opts.port) === PORT)) {
    return this.destroy(new Error('offline fixture only'));
  }
  return connect.apply(this, args);
};
""".replace("PORT", str(int(port))), encoding="ascii")
    env.update(PATH=str(node.parent) + os.pathsep + env["PATH"], DSH_HOME=str(home),
               NODE_OPTIONS='--require="' + guard.as_posix() + '"', DEEPSEEK_API_KEY="fixture",
               DO_NOT_TRACK="1", DSH_TELEMETRY="0", DEEPSEEK_BASE_URL="http://127.0.0.1:" + str(port))
    return env


def qa_command(exe: Path, mode: str) -> list[str]:
    """功能名：定位独立验收进程。适用条件：维护者已指定单独构建的同源程序。
    子功能：只接受固定测试场景和交付目录之外的绝对路径。不适用条件：不向产品传联验开关或环境选项。
    """
    driver = Path(os.environ.get("LINGSHU_QA_DRIVER", ""))
    bundle = Path(exe).resolve(strict=True).parent
    if (mode not in {"first", "studio", "upgrade", "renewal"} or not driver.is_absolute()
            or driver.name != "lingshu-qa.exe" or not driver.is_file()
            or driver.resolve().is_relative_to(bundle)):
        raise ValueError("请先单独构建验收程序，并在测试进程指定 LINGSHU_QA_DRIVER")
    return [str(driver), mode, str(bundle)]


@contextmanager
def trial_studio(exe, folder):
    """功能名：用独立冻结程序打开同源工作台。适用条件：全新 Windows 测试目录。
    子功能：只接受进程新建的子目录，核对两款助手都没有旧设置。不适用条件：不读取现有用户主目录。
    """
    process = subprocess.Popen(qa_command(exe, "studio"), cwd=folder, env=sandbox(folder),
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        url = process.stdout.readline().decode("ascii").strip()
        assert url.startswith("http://127.0.0.1:")
        home = Path(json.loads(process.stdout.readline())).resolve()
        assert home.parent == folder.resolve() and (home / "Lingshu/default").is_dir()
        assert not (home / ".codex").exists() and not (home / ".dsh").exists()
        yield url, home
    finally:
        process.stdin.close()
        try:
            assert process.wait(timeout=15) == 0
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=5)
            raise
        finally:
            process.stdout.close()


def click_assistant(page, url, name, *, label="", repair=False):
    """功能名：只点击一次连接。适用条件：首次打开的工作台或确认修复旧位置。
    子功能：禁用剪贴板，核对零输入、零粘贴、一次点击和默认批准。不适用条件：不预装服务或填写宿主表单。
    """
    from playwright.sync_api import expect

    page.set_default_timeout(10000)
    page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {value: undefined});
        window.setupActions = [];
        for (const type of ['input', 'change', 'paste', 'copy', 'click'])
          document.addEventListener(type, () => window.setupActions.push(type), true);
    """)
    page.goto(url)
    expect(page.locator("[data-v4=ask]")).to_be_disabled()
    expect(page.locator(".pr :is(input,textarea,select):visible")).to_have_count(0)
    if repair:
        page.once("dialog", lambda dialog: dialog.accept())
    title = ("修复 DSH 连接" if repair else "连接 " + name) + label
    page.get_by_role("button", name=title, exact=True).click()
    panel = page.locator(f"[data-assistant={name.lower()}]")
    if label:
        panel = panel.locator("div[data-state]").filter(has=page.get_by_role(
            "button", name=f"✓ {name} 已设置{label}", exact=True))
    expect(panel).to_have_attribute("data-state", "ready")
    expect(page.locator("[data-v4=ask]")).to_be_disabled()
    assert page.evaluate("window.setupActions") == ["click"]
    print("PASS", name, "repair confirmed" if repair else "setup",
          "1 click, 0 edits, clipboard unavailable, ask mode", flush=True)


def service_cycle(results, host):
    """功能名：从真实响应串联七个工具。适用条件：临时实例已明确切到完全访问。
    子功能：核对写入、订正、提炼与撤回读数，全部标识取自本次客户端。不适用条件：不接受预制原件号或隐式批准。
    """
    step = len(results)
    if not step:
        return "identity", {}
    if step == 1:
        return "memory_status", {}
    assert results[1]["mode"] == "full"
    assert "conversation" not in results[0] and results[0]["reason"]=="host"
    title = host + "签收地点"
    if step == 2:
        return "remember", dict(title=title, content="一号柜台",matter="交接演练 "+host)
    assert results[2]["status"] == "saved"
    if step == 3:
        return "update_memory", dict(target=results[2]["id"], title=title, content="二号柜台")
    assert results[3]["status"] == "saved"
    if step == 4:
        return "recall", dict(query=title)
    assert [item["content"] for item in results[4]["items"]] == ["二号柜台"]
    if step == 5:
        return "reflect", dict(title="交接前复核", content="先查当前柜台号",
                               condition="办理交接时", basis=[results[3]["id"]])
    assert results[5]["status"] == "saved"
    if step == 6:
        return "forget", dict(target=results[3]["id"])
    assert results[6]["status"] == "saved"
    if step == 7:
        return "recall", dict(query=title)
    assert step == 8 and not results[7]["items"]
    return None, "七项工具均已实调"


def installed_response(link, program, bundle):
    """功能名：按实际安装的程序核对连接回执。适用条件：已由隔离宿主调用成品。
    子功能：先核程序内容，再分别从测试解释器及当前安装件视角核对真实握手和响应。
    不适用条件：不写入回执，不代替真实客户端请求，不加载用户程序。
    """
    from hashlib import sha256
    from types import SimpleNamespace
    from unittest.mock import patch
    from lingshu.adapters import persona_status

    assert program.is_absolute() and program.name == "lingshu-mcp.exe" and not program.is_symlink()
    assert sha256(program.read_bytes()).digest() == sha256((bundle / program.name).read_bytes()).digest()
    assert not link.responded(), "宿主回执不得用于独立的验收解释器"
    actual = link.read()
    assert actual["assistant"] == link.host and actual["delivered_version"]
    assert actual["discovery"] == actual["response"] and actual["response"] != link.revision()
    # 只给测试进程内的读取器指明真实程序位置。文件、进程和原始回执均不修改。
    with patch.object(persona_status, "sys", SimpleNamespace(executable=str(program), frozen=True)):
        assert link.revision() == actual["response"]
        assert link.responded()
    assert link.read() == actual
