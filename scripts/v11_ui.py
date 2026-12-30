"""临时工作台和隔离 DSH 七工具的串行验收共用入口。"""

from contextlib import contextmanager, ExitStack
import os
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from lingshu.adapters.instance import open_instance
from lingshu.desktop import LocalStudio
from lingshu.persona import Persona
from scripts.v4_qa import CPU_BROWSER, trial_studio
from scripts.v11_client import client
from scripts.v11_shell import launch


@contextmanager
def desk(opts, width=1366, height=900, *, instance=None, shell=False):
    """功能名：创建隔离工作台。适用条件：已安装 DSH 和浏览器，使用临时源代码或解压件。
    子功能：启动真实页面和本机标准流，隔离工作目录和两个助手的配置位置，宽窄屏分别验收。
    不适用条件：不使用日常目录、真实数据或推理服务。
    """
    with TemporaryDirectory(prefix="v11-check-") as tmp, ExitStack() as stack:
        folder = Path(tmp)
        stop_studio = None
        if opts.bundle and shell:
            assert instance is None
            bundle = copytree(opts.bundle, folder / opts.bundle.name)
            url, home, stop_studio = stack.enter_context(
                launch(bundle / "lingshu-mcp.exe", folder, allow_stop=True)
            )
            root = home / "AppData/Local/Lingshu/default"
        elif opts.bundle:
            assert instance is None
            url, home = stack.enter_context(
                trial_studio(opts.bundle / "lingshu-mcp.exe", folder)
            )
            root = home / "Lingshu/default"
        else:
            home = folder
            root = instance or folder / "Lingshu/default"
            stack.enter_context(
                patch.dict(
                    os.environ,
                    dict(DSH_HOME=str(home / ".dsh"), CODEX_HOME=str(home / ".codex")),
                )
            )
            studio = LocalStudio()
            stop_studio = studio.stop
            stack.callback(studio.stop)
            url = studio.start("instance" if instance else "new_instance", root)
        owner = Persona(open_instance(root))
        pw = stack.enter_context(sync_playwright())
        browser = pw.chromium.launch(args=CPU_BROWSER)
        stack.callback(browser.close)
        context = browser.new_context(viewport={"width": width, "height": height})
        stack.callback(context.close)
        context.set_default_timeout(9300)
        errors = []
        context.on("weberror", lambda error: errors.append(str(error.error)))
        page = context.new_page()
        page.goto(url)
        expect(page.locator(".pr-switch")).to_be_visible()
        call = stack.enter_context(client(opts, root))

        def visit(name):
            """功能名：从当前页面进入指定功能。适用条件：合成浏览器。
            子功能：小屏先点开侧栏。不适用条件：不通过内部接口代替操作。
            """
            if width < 800:
                page.locator("#top [data-action=menu]").click()
            target = page.locator(
                f"#desk-more [data-id={name}], #desk-more [data-action={name}]"
            )
            if target.count():
                page.locator("#rail [data-desk=more]").click()
                target.click()
            else:
                page.locator(
                    f"#rail [data-id={name}], #rail [data-action={name}]"
                ).click()

        def check(stage, output=None):
            """功能名：核查临时界面。适用条件：功能已显示。
            子功能：检查浏览器异常、横向溢出和可选合成页面截图。不适用条件：不保存真实资料。
            """
            assert not errors, (stage, errors)
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            ), stage
            if output:
                page.screenshot(
                    path=Path(output) / f"{stage}-{width}.png",
                    full_page=True,
                    animations="disabled",
                )

        yield SimpleNamespace(
            page=page,
            stop_studio=stop_studio,
            call=call,
            owner=owner,
            visit=visit,
            check=check,
            home=home,
            root=root,
            width=width,
        )
        assert not errors, errors
