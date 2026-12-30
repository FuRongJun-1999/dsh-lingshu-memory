"""隔离 DSH 的来源识别与临时 Codex 接入。只使用本机合成文件。"""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters import assistant
from lingshu.adapters.instance import open_instance
from lingshu.adapters.persona_sources import detect
from lingshu.adapters.personas import Directory
from lingshu.persona import Persona
from scripts.persona_directory import workspace
from scripts.v11_client import client, options
from scripts.v11_codex import application, current, responder
from scripts.v11_profile import confirmed

FAKE = "我是墨玉瓶，合成身份。"


def legacy(folder, plugin="@furongjun1999/dsh-soul-file", *, nested=True):
    """功能名：构造临时的灵魂插件。适用条件：指定全新 DSH 目录。
    子功能：支持原预设中的插件和单一插入行。不适用条件：不写入真实 DSH 文件。
    """
    cap = folder / "soul"
    cap.mkdir(exist_ok=True)
    file = cap / "demo.md"
    file.write_text(FAKE, encoding="utf8")
    path = folder / "profiles/web/cordis.patch.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    row = dict(id="soul-file", name=plugin, config=dict(identity="demo"))
    block = (
        dict(id="preset-ptc", config=dict(plugins=[row]))
        if nested
        else dict(insert=[row])
    )
    path.write_text(json.dumps([block]), encoding="utf8")
    return file, path


def run(opts):
    """功能名：复查来源识别。适用条件：已安装 DSH 和临时受管连接。
    子功能：核对明确冲突、禁用、旧服务、普通纪律、未知和重新启用。不适用条件：不伪造模型行为。
    """
    with workspace() as (tmp, group, store):
        root = store.path.parent
        owner = Persona(store)
        assert (
            owner.local("assistant", dict(action="connect", host="dsh"))["state"]
            == "ready"
        )
        folder = tmp / "dsh"
        path = folder / "cordis.patch.yml"
        entry = assistant.inspect("dsh", assistant._read(path)).entry

        def badge():
            """功能名：读取实际管理状态。适用条件：只有受管测试 DSH。
            子功能：指定库和入口核对。不适用条件：不查询正文。
            """
            return group.list(store.scope.owner)["items"][0]["connections"][0]

        assert not badge()["tools"]
        with client(opts, root, entry=entry) as call:
            status = call("memory_status")
            view = badge()
            assert (
                view["tools"]
                and view["called"]
                and view["delivered"]
                and not view["verified"]
            )
            assert status["persona"] == store.scope.owner
            old, config = legacy(folder)
            assert badge()["conflict"] and not badge()["delivered"]
            assert FAKE not in str(badge())
            blank = old.read_text(encoding="utf8")
            old.write_text("", encoding="utf8")
            assert not badge()["conflict"]
            old.write_text(blank, encoding="utf8")
            assert badge()["conflict"]
            raw = json.loads(config.read_text(encoding="utf8"))
            raw[0]["config"]["plugins"][0]["disabled"] = True
            config.write_text(json.dumps(raw), encoding="utf8")
            assert not badge()["conflict"]
            config.write_text(
                json.dumps(
                    [
                        dict(
                            insert=[
                                dict(
                                    id="lingshu-memory",
                                    name="@deepseek-ai/dsh-mcp-client",
                                    config=dict(
                                        serverName="lingshu-memory",
                                        command="memory",
                                        args=[],
                                    ),
                                )
                            ]
                        )
                    ]
                ),
                encoding="utf8",
            )
            assert not badge()["conflict"]
            config.write_text(
                json.dumps(
                    [
                        dict(
                            id="system-prompt",
                            config=dict(
                                personaPrefix="工作纪律\n先核对材料。你是项目成员时，也请先复查。"
                            ),
                        )
                    ]
                ),
                encoding="utf8",
            )
            assert not badge()["conflict"]
            assert call("memory_status")["chat_code"] == status["chat_code"]
            config.write_text(
                json.dumps([dict(id="system-prompt", config=dict(personaPrefix=FAKE))]),
                encoding="utf8",
            )
            assert badge()["conflict"]
            config.write_text("[broken", encoding="utf8")
            assert detect("dsh", path).uncertain
            assert detect(None, None).uncertain
        print(
            "M3 DSH connected, identical chat after normal rules; nested, duplicate, empty, disabled, legacy, unknown, re-enable PASS"
        )


def codex(exe):
    """功能名：实际 Codex 握手。适用条件：空白用户与回环测试端。
    子功能：区分说明版本、工具调用、工作约定和显式人格。不适用条件：无账号、无模型。
    """
    with TemporaryDirectory() as folder, responder() as host:
        tmp = Path(folder)
        with patch.dict(
            os.environ, dict(CODEX_HOME=str(tmp / ".codex"), DSH_HOME=str(tmp / ".dsh"))
        ):
            store = open_instance(tmp / "library", create=True)
            owner = Persona(store)
            confirmed(owner)
            assert (
                owner.local("assistant", dict(action="connect", host="codex"))["state"]
                == "ready"
            )
            group = Directory(store, Persona)
            path = tmp / ".codex/config.toml"
            with application(tmp, exe, host) as (invoke, _):
                tid = current(tmp, invoke)
                result = invoke(
                    "mcpServer/tool/call",
                    threadId=tid,
                    server="lingshu",
                    tool="memory_status",
                    arguments={},
                )
                assert (
                    json.loads(result["content"][0]["text"])["persona_version"]
                    == owner.profile_version()
                )
                entry = group.list(store.scope.owner)["items"][0]["connections"][0]
                assert entry["delivered"] and entry["called"] and not entry["verified"]
                confirmed(owner, "edit", prompt="我是另一版。")
                assert not group.list(store.scope.owner)["items"][0]["connections"][0][
                    "delivered"
                ]
            raw = path.read_text(encoding="utf8")
            path.write_text(
                'developer_instructions = "修改前先验证项目。"\n' + raw, encoding="utf8"
            )
            assert not detect("codex", path).sources
            path.write_text(
                'developer_instructions = "我是画册管理员。"\n' + raw, encoding="utf8"
            )
            assert detect("codex", path).sources
        print(
            "M3 Codex real status/version, changed version pending, ordinary rules vs persona PASS"
        )


if __name__ == "__main__":
    run(options(sys.argv[1:3]))
    if len(sys.argv) > 3:
        codex(Path(sys.argv[3]))
