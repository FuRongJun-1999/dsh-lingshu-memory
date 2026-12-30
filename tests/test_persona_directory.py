"""正式库管理边界、恢复中断以及旧窗口保护。"""

import unittest
from pathlib import Path
from unittest.mock import patch

from lingshu.adapters import persona_backups as archives, renewal_data
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from lingshu.studio.session import Session
from scripts.persona_directory import workspace, add


class DirectoryCase(unittest.TestCase):
    def test_open(self):
        """功能名：验证选择与配置过期。适用条件：同一工作台两个同名实例。
        子功能：不能指定目录或用旧窗口改权限。不适用条件：不连接外部配置。
        """
        with workspace() as (_, group, a):
            b = add(group, a)
            studio = Session(a, persona=Persona(a))
            cmd = dict(op="instance", config=studio.config, command="personas")
            with self.assertRaises(Rejected):
                studio.request(
                    dict(cmd, input=dict(action="open", id=str(a.path.parent)))
                )
            studio.request(dict(cmd, input=dict(action="open", id=b.scope.owner)))
            with self.assertRaisesRegex(Rejected, "stale_settings"):
                studio.request(
                    dict(cmd, command="switch", input=dict(expected=0, mode="full"))
                )
            state = studio.request(dict(op="state"))
            self.assertNotEqual(state["config"], studio.config)
            cfg = dict(cmd, config=state["config"])
            self.assertEqual(
                studio.request(dict(cfg, input=dict(action="list")))["selected"],
                b.scope.owner,
            )
            with self.assertRaises(Rejected):
                studio.request(
                    dict(cfg, input=dict(action="open", id=a.scope.owner, path=".."))
                )

    def test_restore_interruption(self):
        """功能名：验证断电后首次恢复。适用条件：合成实例，备份后权限发生变化。
        子功能：模拟覆盖中断，重开取回原状态，隔离副本不受牵连。不适用条件：不模拟真实磁盘故障。
        """
        with workspace() as (_, group, store):

            def op(action, **fields):
                """功能名：执行本机备份动作。适用条件：临时原库。
                子功能：传递确认与版本。不适用条件：外来地址。
                """
                return group.request(store, dict(action=action, **fields))

            saved = op("backup")
            Persona(store).switch("full", 0)
            root = store.path.parent
            before = renewal_data.stamp(root)
            p = op("restore_preview", id=saved["id"])
            original = Path.rename

            def fail(path, destination):
                """功能名：模拟清单发布前中断。适用条件：只有被测原件路径。
                子功能：目录已替换时停止。不适用条件：不在真实库触发。
                """
                if destination == store.path:
                    raise KeyboardInterrupt
                return original(path, destination)

            with (
                patch.object(Path, "rename", fail),
                self.assertRaises(KeyboardInterrupt),
            ):
                op("restore", id=saved["id"], stamp=p["stamp"], confirmed=True)
            self.assertTrue((root / archives.BARRIER).exists())
            reopened = open_instance(root)
            self.assertEqual(reopened.scope, store.scope)
            self.assertEqual(renewal_data.stamp(root), before)
            self.assertFalse((root / archives.BARRIER).exists())
