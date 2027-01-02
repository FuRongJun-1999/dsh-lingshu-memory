"""在指定的临时解压副本里验收 Windows 实际程序。每次只认本次 Shell 返回的进程。"""

from __future__ import annotations

from argparse import ArgumentParser
from io import BytesIO
import os
import re
from pathlib import Path
from shutil import copytree
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

from lingshu.adapters import backup_access, backup_package as package, backup_seal as seal, renewal_data
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from scripts import v11_shell
from scripts.v4_feedback import tools
from scripts.v4_t import trial_screen


class Trial:
    def __init__(self):
        """功能名：初始化本次窗口标识。适用条件：Shell 启动前。
        子功能：只保存本次驱动取得的新进程。不适用条件：禁止传入桌面上其他进程的编号。
        """
        self.pid = self.top = None

    def capture(self, original, pid, version):
        """功能名：记下已匹配版本的测试窗口。适用条件：本次 Shell 启动回调。
        子功能：原始首屏检查完成才登记。不适用条件：不接受已有主窗口。
        """
        assert self.pid is None
        self.top = original(pid, version)
        self.pid = pid
        return self.top

    def mine(self, handle):
        """功能名：约束控件所属进程。适用条件：仅本次临时程序。
        子功能：主窗口、子控件同时复核。不适用条件：不发送全局键盘或鼠标。
        """
        import win32gui as ui
        import win32process as process

        return all(ui.IsWindow(w) and process.GetWindowThreadProcessId(w)[1] == self.pid
                   for w in (self.top, handle))

    def find(self, title, *, limit=15):
        """功能名：等待本次进程的指定弹窗。适用条件：已确认程序标题。
        子功能：仅从当前实例中读取标题，超时即停。不适用条件：不按焦点判断。
        """
        import win32gui as ui

        end = monotonic() + limit
        while monotonic() < end:
            windows = []
            ui.EnumWindows(lambda h, found: found.append(h) or True, windows)
            pattern = re.compile(re.escape(title)) if isinstance(title, str) else title
            matches = [h for h in windows if self.mine(h) and pattern.fullmatch(ui.GetWindowText(h))]
            if matches:
                result, = matches
                sleep(.25)
                return result
            sleep(.07)
        known = ("灵枢 · 从文件恢复", "灵枢 · 本机试恢复通过", "备份与恢复", "灵枢 · 查看检查结果")
        raise AssertionError(("UI timeout", title, [s for s in known if any(self.mine(h) and ui.GetWindowText(h) == s for h in windows)]))

    def children(self, dialog):
        """功能名：核对弹窗子控件。适用条件：临时程序尚未退出。
        子功能：只接受与启动窗口同进程的子控件。不适用条件：不读取任何用户输入。
        """
        import win32gui as ui
        import win32con as c

        assert self.mine(dialog)
        items = []
        ui.EnumChildWindows(dialog, lambda h, found: found.append(h) or True, items)
        return [w for w in items if self.mine(w) and ui.GetWindowLong(w, c.GWL_STYLE) & c.WS_VISIBLE]

    def file(self, title, path, folder):
        """功能名：为当前程序的系统对话框给定测试位置。适用条件：本次自建临时文件夹。
        子功能：仅给同进程明确的文件名输入框赋值并选择确定。不适用条件：不覆盖用户已有文件。
        """
        import win32gui as ui
        import win32con as c

        assert path.parent.samefile(folder) and path.is_absolute()
        target = self.find(title)
        assert ui.GetClassName(target) == "#32770"
        sleep(.65)
        items = self.children(target)
        edits = [w for w in items if ui.GetClassName(w) == "Edit" and ui.GetClassName(ui.GetParent(w)) == "ComboBox"]
        accept = [w for w in items if ui.GetClassName(w) == "Button" and ui.GetDlgCtrlID(w) == c.IDOK]
        _, top, _, bottom = ui.GetWindowRect(target)
        # 新版文件框上方还可能出现一个搜索框，只接受下面的文件名输入框。
        edits = [w for w in edits if ui.GetDlgCtrlID(w) in (1001, 1148)
                 and ui.GetWindowRect(w)[1] > (top + bottom) / 2]
        assert len(edits) == len(accept) == 1, (len(edits), len(accept))
        assert self.mine(edits[0]) and self.mine(accept[0])
        assert ui.SendMessage(edits[0], c.WM_SETTEXT, 0, str(path))
        sleep(.15)
        ui.PostMessage(accept[0], c.BM_CLICK, 0, 0)
        sleep(.18)

    def okay(self, title):
        """功能名：确认本次成功提示。适用条件：确认没有其他选择。
        子功能：只选系统确定按钮。不适用条件：不接受带覆盖询问的提示。
        """
        import win32gui as ui
        import win32con as c

        popup = self.find(title)
        ok, = [w for w in self.children(popup) if ui.GetClassName(w) == "Button"]
        assert self.mine(ok)
        # 单按钮的系统提示在不同 Windows 构建上也可能标记为 IDCANCEL。
        assert ui.GetClassName(popup) == "#32770" and ui.GetDlgCtrlID(ok) in {c.IDOK, c.IDCANCEL}
        ui.PostMessage(ok, c.BM_CLICK, 0, 0)
        sleep(.25)

    def confirm_pair(self):
        """功能名：同意将两份合成材料存放到本轮两个不同的临时位置。适用条件：专用测试副本刚完成两次选址。
        子功能：核对进程、弹窗标题与两个按钮身份。不适用条件：不处理其他程序或真实目录的确认。
        """
        import win32gui as ui
        import win32con as c

        popup = self.find("分开保管")
        buttons = [w for w in self.children(popup) if ui.GetClassName(w) == "Button"]
        assert len(buttons) == 2 and ui.GetClassName(popup) == "#32770"
        actions = {ui.GetDlgCtrlID(w): w for w in buttons}
        assert set(actions) == {c.IDYES, c.IDNO} and self.mine(actions[c.IDYES])
        ui.PostMessage(actions[c.IDYES], c.BM_CLICK, 0, 0)
        sleep(.2)

    def choose(self, title, count):
        """功能名：点选合成副本审查窗口。适用条件：只读同人格和核对前的两个控件。
        子功能：第一屏用键盘启动核验，同人格页面按退出移除副本。不适用条件：不授权启用新工作库。
        """
        import win32gui as ui
        import win32con as c

        popup = self.find("灵枢 · " + title)
        controls = sorted((w for w in self.children(popup) if ui.GetClassName(w) == "Button"),
                          key=lambda w: ui.GetWindowRect(w)[0])
        assert len(controls) == count
        btn = controls[-1]
        assert self.mine(btn)
        import win32api
        inner = ui.GetParent(ui.GetParent(btn))
        assert self.mine(inner) and ui.GetParent(inner) == popup
        assert ui.GetClassName(inner) == "TkChild" and ui.GetClassName(popup) == "TkTopLevel"
        assert ui.IsWindowVisible(popup) and title in {"从文件恢复", "本机试恢复通过"}
        # 将聚焦事件仅发给测试窗口的 Tk 子控件，不移动桌面鼠标、不发全局按键。
        ui.PostMessage(inner, c.WM_SETFOCUS, 0, 0)
        sleep(.12)
        sequence = (c.VK_TAB, c.VK_RETURN) if title == "从文件恢复" else (c.VK_ESCAPE,)
        for vk in sequence:
            assert self.mine(btn)
            code = win32api.MapVirtualKey(vk, 0) * 65536
            ui.PostMessage(btn, c.WM_KEYDOWN, vk, code + 1)
            ui.PostMessage(btn, c.WM_KEYUP, vk, 0xC0000001 + code)
            sleep(.16)
        sleep(.4)
        assert not ui.IsWindow(popup) or ui.GetWindowText(popup) != "灵枢 · " + title

    def exercise(self, args):
        """功能名：真实安装件的原生导出与试恢复。适用条件：一次一个隔离的宿主和一套临时用户目录。
        子功能：核对密文、原件及只读返回。不适用条件：不表示人工验收或真实资料试用。
        """
        with TemporaryDirectory(prefix="ls-b6-shell-") as temp:
            folder = Path(temp)
            bundle = copytree(args.bundle, folder / args.bundle.name)
            launch = v11_shell.activate
            with patch.object(v11_shell, "activate", lambda pid, version: self.capture(launch, pid, version)), \
                    v11_shell.launch(bundle / "lingshu-mcp.exe", folder) as (url, home):
                base = home / "AppData/Local/Lingshu"
                root = base / "default"
                owner = Persona(open_instance(root))
                with tools(args, root) as ask:
                    assert ask("memory_status")["mode"] == "ask"
                    owner.switch("full", owner.dashboard()["revision"])
                    assert ask("remember", title="真实安装件", content="GRASS-506", area="common")["status"] == "saved"
                    owner.switch("ask", owner.dashboard()["revision"])
                    assert ask("remember", title="本机待核", content="WAIT-932", area="common")["status"] == "pending"
                before = renewal_data.stamp(root)
                box = home / "shell-backup.lingshu"
                key = folder / "separate" / "pair.lingshu-key" if args.portable else None
                if key:
                    key.parent.mkdir()
                assert not box.exists()
                with trial_screen(url) as page:
                    page.locator("#rail [data-id=directory]").click()
                    page.locator("[data-pm=history]").first.click()
                    page.locator("[data-pm=export]").click()
                    choice = "portable" if key else "account"
                    label = "换机备份" if key else "当前账户保护"
                    page.locator(f"[data-pm=export_{choice}]").click()
                    info = backup_access.summary(owner.store)
                    assert (info["active"], info["pending"]) == (1, 1)
                    prefix = backup_access.label(info) + " · " + label + " · 批次 "
                    self.file(re.compile(re.escape(prefix) + "[a-f0-9]{8}"), box, home)
                    if key:
                        self.file("另存配套恢复文件 · 推荐其他离线设备", key, key.parent)
                        self.confirm_pair()
                    self.okay("备份与恢复")
                    assert box.exists() and b"GRASS-506" not in box.read_bytes()
                    print("PASS packaged Windows export", choice, flush=True)
                    raw = BytesIO()
                    seal.unseal(box, raw, key)
                    assert package.unpack(raw, choice)["overview"]["pending"] == 1
                    page.locator("[data-pm=history]").first.click()
                    page.locator("[data-pm=restore_file]").click()
                    self.file("选择灵枢加密备份", box, home)
                    if key:
                        self.file("选择一起生成的恢复文件", key, key.parent)
                    self.choose("从文件恢复", 2)
                    self.choose("本机试恢复通过", 4)
                    for _ in range(50):
                        if not list((base / "transfers").iterdir()):
                            break
                        sleep(.1)
                    assert not list((base / "transfers").iterdir())
                    assert not (base / "recovered/active").exists()
                assert renewal_data.stamp(root) == before
                print("PASS packaged restore, source unchanged, no duplicate or staging")


def main():
    """功能名：限制为本轮 Windows 合成验收。适用条件：安装件、真实宿主已显式指定。
    子功能：拒绝没有设备屏蔽或错误平台的执行。不适用条件：不执行模型。
    """
    if not __debug__ or sys.platform != "win32" or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("需要 Windows、开启断言并继承 GPU 屏蔽设置")
    p = ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--dsh", type=Path)
    group.add_argument("--codex", type=Path)
    p.add_argument("--node", type=Path)
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--portable", action="store_true")
    args = p.parse_args()
    if args.dsh and not args.node:
        p.error("缺少 Node")
    Trial().exercise(args)


if __name__ == "__main__":
    main()
