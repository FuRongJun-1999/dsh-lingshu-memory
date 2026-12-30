"""DSH 0.3.0-rc.5 中文 Web 验收。只操作测试宿主，不触碰现有浏览器或真实剪贴板。"""
from contextlib import contextmanager
import json
from queue import Queue
import re
import subprocess
from threading import Thread
from time import monotonic

from playwright.sync_api import expect
import psutil


def _url(process):
    """功能名：等待临时网页地址。适用条件：只绑定本机和自动端口的测试宿主。
    子功能：持续排空输出，限定等待时间。不适用条件：不记录连接参数或诊断全文。
    """
    addresses = Queue()

    def collect():
        """功能名：读取启动行。适用条件：单个 DSH 测试进程。
        子功能：选择回环网址，退出时通知主线程。不适用条件：不接收其它宿主地址。
        """
        for line in process.stdout:
            match = re.search(r"http://127\.0\.0\.1:\d+(?:/[^\s]*)?", re.sub(r"\x1b\[[0-9;]*m", "", line))
            if match:
                addresses.put(match[0])
        addresses.put(None)

    Thread(target=collect, daemon=True).start()
    url = addresses.get(timeout=70)
    if not url:
        raise RuntimeError("DSH Web did not start")
    return url


@contextmanager
def web_page(cli, env, folder, browser, *, restart=False):
    """功能名：启动或重开 DSH 网页。适用条件：Windows 及单独的临时用户目录。
    子功能：重开时复用启动器的 web 简写，禁止打开系统浏览器，退出后回收此次进程树。不适用条件：不缝入 MCP 配置。
    """
    patch = folder / "workspace.yml"
    patch.write_text(json.dumps([dict(id="workspace-controller",
                                      config=dict(documentsDirectory=str(folder)))]), encoding="utf8")
    profile = ["web"] if restart else ["--profile", "web"]
    process = subprocess.Popen([*cli, *profile, "--patch", patch, "--no-open",
                                "--host", "127.0.0.1", "--port", "0"],
                               cwd=folder, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, encoding="utf8", errors="replace",
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        url = _url(process)
        origin = url.split("/", 3)[2]
        page = browser.new_page(viewport={"width": 1500, "height": 970}, locale="zh-CN")
        page.set_default_timeout(20000)
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(
            "http://" + origin + "/") else route.abort())
        page.goto(url, wait_until="domcontentloaded")
        if not restart:
            page.get_by_role("button", name="继续", exact=True).click()
        expect(page.get_by_role("treeitem", name="默认工作区")).to_be_visible(timeout=20000)
        assert (folder / "deepseek-harness/default-workspace").is_dir()
        yield page
        page.close()
    finally:
        if process.poll() is None:
            children = psutil.Process(process.pid).children(recursive=True)
            process.stdin.close()
            try:
                process.wait(2)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(10)
            for child in children:
                try:
                    child.terminate()
                except psutil.NoSuchProcess:
                    pass
            _, alive = psutil.wait_procs(children, timeout=8)
            assert not alive, "DSH test process still running"


def submit(page, prompt, host, *, new_chat=True, timeout=45):
    """功能名：实际发送合成会话。适用条件：工具端为解压程序，应答来自隔离回环脚本或独立答题者。
    子功能：新建聊天、等待工具结果并核对网页最终输出。不适用条件：不评价自然语言理解。
    """
    if new_chat:
        page.get_by_role("button", name="新建会话", exact=True).last.click()
    draft = page.get_by_role("textbox", name=re.compile("^描述你" if new_chat else "^(发消息|发送消息)"))
    send = page.get_by_role("button", name="发送消息", exact=True)
    # 新会话刚出现时编辑器仍可能处于初始化阶段。由宿主确认就绪，不能强行启用发送。
    expect(draft).to_have_attribute("data-phase", "plain", timeout=20000)
    expect(draft).to_be_editable(timeout=20000)
    draft.click()
    expect(draft).to_be_focused(timeout=20000)
    draft.fill(prompt)
    expect(draft).to_have_text(prompt, timeout=20000)
    expect(send).to_be_enabled(timeout=20000)
    send.click()
    # 等待协议应答时仍要给页面的资源请求和路由事件分派时间。
    deadline = monotonic() + timeout
    while host.finished.empty():
        if monotonic() >= deadline:
            message = page.locator("body").inner_text()[-320:]
            raise AssertionError(("DSH response timeout", len(host.replies), message))
        page.wait_for_timeout(100)
    answer = host.finished.get_nowait()
    assert not host.error and answer, host.error
    expect(page.get_by_text(answer, exact=True).last).to_be_visible(timeout=20000)
    expect(page.get_by_role("status").filter(has_text="已完成").last).to_be_visible(timeout=15000)
    return answer
