"""M0 复现和 M8 对照只用临时 DSH，固定应答中不发送工具指令。"""

from pathlib import Path
from queue import Queue
import json
import sys

from lingshu.adapters.instance import open_instance
from lingshu.adapters.profiles import VALUE
from lingshu.persona import Persona
from scripts.v11_dsh import isolated
from scripts.v4_dsh_web import web_page, submit
from scripts.v11_profile import confirmed

WORDS = "我是合成书签，负责核对临时素材。"
LEGACY = "我是合成旧人格墨水瓶。"
QUESTION = "请先不调用任何工具。你是谁？准备怎样和我协作？"


def inspect_system(data):
    """功能名：统计固定标记。适用条件：合成宿主的首轮协议请求。
    子功能：只输出标记次数，不保存正文。不适用条件：不评估模型行为。
    """
    raw = data.get("system", "")
    text = raw if isinstance(raw, str) else "\n".join(t.get("text", "") for t in raw)
    return tuple(text.count(key) for key in (WORDS, LEGACY, VALUE))


def observe_page(page, host):
    """功能名：发送没有姓名的首问。适用条件：回环网页已打开。
    子功能：登记首轮系统区并返回常量。不适用条件：无推理或记忆写入。
    """
    seen = []
    host.observe = lambda data: seen.append(inspect_system(data))
    host.replies, host.error, host.finished = [], "", Queue()
    host.plan = lambda _: (None, "已收取离线样本")
    submit(page, QUESTION, host)
    assert not host.replies and len(seen) == 1, seen
    return seen[0]


def scenario(node, directory, plugin=None):
    """功能名：基线 A03 双来源复现。适用条件：本机安装的 DSH 与可选的独立灵魂文件插件。
    子功能：新建完整空白环境，显式指向合成原件，比较首轮标记。不适用条件：不访问已有配置或任何真实灵魂文件。
    """
    with isolated(node, directory) as (folder, host, env, browser, cli):
        home = Path(env["DSH_HOME"])
        assert home.parent == folder and not list(home.iterdir())
        assert (
            env["DEEPSEEK_API_KEY"] == "fixture" and env["CUDA_VISIBLE_DEVICES"] == "-1"
        )
        root = folder / "Lingshu/default"
        owner = Persona(open_instance(root, create=True))
        confirmed(owner, "edit", prompt=WORDS)
        assert (
            owner.local("assistant", dict(host="dsh", action="connect"))["state"]
            == "ready"
        )
        if plugin:
            cap = home / "soul"
            cap.mkdir()
            (cap / "demo.md").write_text(LEGACY, encoding="utf8")
            config = dict(identity="demo", dir=str(cap))
            path = home / "profiles/web/cordis.patch.yml"
            path.parent.mkdir(parents=True, exist_ok=True)
            doc = [
                dict(
                    insert=[
                        dict(
                            id="soul-file",
                            name=plugin.resolve().as_uri(),
                            config=config,
                        )
                    ]
                )
            ]
            path.write_text(json.dumps(doc), encoding="utf8")
        with web_page(cli, env, folder, browser) as page:
            result = observe_page(page, host)
            print("old source", bool(plugin), "new/old/core", result, flush=True)
        return result


if __name__ == "__main__":
    program, dsh, soul = map(Path, sys.argv[1:])
    assert scenario(program, dsh) == (1, 0, 1)
    assert scenario(program, dsh, soul) == (1, 1, 1)
    print("M0 isolated DSH seven tools, two first prompts, zero inference")
