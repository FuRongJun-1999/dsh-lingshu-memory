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
def web_page(cli, env, folder, browser):
    """功能名：启动全新 DSH 网页。适用条件：Windows 及单独的临时用户目录。
    子功能：指定空白文档目录，禁止打开系统浏览器，退出后回收此次进程树。不适用条件：不缝入 MCP 配置。
    """
    patch = folder / "workspace.yml"
    patch.write_text(json.dumps([dict(id="workspace-controller",
                                      config=dict(documentsDirectory=str(folder)))]), encoding="utf8")
    process = subprocess.Popen([*cli, "--profile", "web", "--patch", patch, "--no-open",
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


def connect(page, studio, entry):
    """功能名：从工作台逐行复制到 DSH。适用条件：空白连接器列表。
    子功能：核对应用实际生成的字段与通用 JSON，实点测试连接。不适用条件：不读写现有助手配置。
    """
    def button(text):
        """功能名：按可见名称定位。适用条件：中文测试宿主。
        子功能：精确匹配按钮。不适用条件：不自动选择相近动作。
        """
        return page.get_by_role("button", name=text, exact=True)

    button("插件").click()
    page.get_by_role("switch", name="启用 连接器", exact=True).click()
    page.get_by_role("tab", name="连接器", exact=True).click()
    button("添加 MCP 服务器").click()
    page.get_by_role("tab", name="本地命令", exact=True).click()
    studio.locator(".pr select").select_option("fields")
    fields = studio.locator(".pr-field input")
    expect(fields).to_have_count(4)
    assert not studio.locator(".pr :is(input,textarea):visible:not([readonly])").count()
    for i, value in enumerate(["lingshu", entry["command"], *entry["args"]]):
        if i > 1:
            button("添加参数").click()
        name = ("名称", "启动命令")[i] if i < 2 else f"第 {i-1} 个参数"
        studio.evaluate("delete window.copied")
        studio.get_by_role("button", name="复制" + name, exact=True).click()
        copied = studio.evaluate("window.copied")
        assert copied == value
        page.get_by_role("textbox", name=name, exact=True).fill(copied)
    button("保存").click()
    dialog = page.get_by_role("dialog", name="运行本地命令？")
    expect(dialog).to_contain_text(entry["command"])
    dialog.get_by_role("checkbox").check()
    button("保存并运行").click()
    button("lingshu 的设置").click()
    button("测试连接").click()
    expect(page.get_by_text("连接成功，共 7 个工具", exact=True)).to_be_visible(timeout=30000)


def submit(page, prompt, host):
    """功能名：实际发送合成会话。适用条件：工具端为解压程序，应答仅来自固定脚本。
    子功能：新建聊天、等待工具结果并核对网页最终输出。不适用条件：不评价自然语言理解。
    """
    page.get_by_role("button", name="新建会话", exact=True).last.click()
    page.get_by_role("textbox", name=re.compile("^描述你")).fill(prompt)
    page.get_by_role("button", name="发送消息", exact=True).click()
    # 等待协议应答时仍要给页面的资源请求和路由事件分派时间。
    deadline = monotonic() + 45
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
