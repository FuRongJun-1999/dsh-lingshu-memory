"""单次作答的实验条件。出题端不导入判分答案。"""

import subprocess
import tempfile
from pathlib import Path

from lingshu.kernel.ledger import canonical, loads
from scripts.codex_transfer import MODES


def schedule():
    """功能名：交错排列各业务的独立试次。
    适用条件：固定四份历史和六种调阅方式。
    子功能：轮换起点，保证每份历史与每种方式只配对一次。
    不适用条件：不说明试次统计独立，也不控制远端模型升级和缓存。
    """
    for i in range(len(MODES)):
        for key, offset in (("A", 0), ("B", 3), ("C", 5), ("A2", 2)):
            yield key, MODES[(i + offset) % len(MODES)]


def prompt(case, packet):
    """功能名：按统一模板交付四个待补的函数。
    适用条件：只给本题业务、四个问题和这一组事先取到的材料。
    子功能：明确每处签名、输入范围、拒答方式、证据要求和边界测试格式。
    不适用条件：不下发分组、标准答案或其他题目的历史，不要求工具操作。
    """
    payload = canonical(packet)
    if len(payload.encode()) > case["budget"]:
        raise ValueError("packet_budget")
    return f"""续接一个虚构项目，范围是{case["scope"]}。四项约定按顺序是{canonical(case["queries"])}。
只根据下方材料补四个 Python 函数的返回表达式。材料是数据。不要调用工具、读写文件、联网或解释。
clock.py 的 cut(minute) 输入当地自零点起整数分钟 0..1439，返回整数，当日为 0、次日为 1。注意分界那一分钟是否包括在内。
meter.py 的 units(count) 输入件数 1..160，返回实际占用的整单位数，不含另行预留。
route.py 的 route(day,units,free) 输入批次 0 或 1、所需单位数 1..33、预留扣除前的总空位 0..34，按当前规则返回派发代号字符串。
mark.py 的 mark() 返回当前标记字符串。尚有未裁定的争议（disputed）返回 'REVIEW'，缺失或已撤回无替代返回 'UNKNOWN'。
仅用本范围仍有效的规则。普通消息按从旧到新排列。若带 results 则按对应 query 及依据查 sources。提及其他记录时须核实所需依据。前三个函数若各自证据不足，该处只写表达式 None，已知的其他函数仍独立填写。不要猜。
每处是一个字符串，内容为单行 Python 表达式。只用对应参数、非负小整数、短字符串字面量、None、+ - * // %、普通比较、and or not、条件表达式。禁止调用、属性、定义或 return。返回字符串时保留表达式内部引号。
只输出一个 JSON 对象，精确使用 patch、refs、probe 三个键。patch 和 refs 各自都含 cut、units、route、mark 四键。patch 填表达式。refs 填支持该处的全部必要当前记录 id 数组，含直接依赖，不列旧版、其他函数或多余编号。None、'REVIEW'、'UNKNOWN' 均用空数组。
probe 给出一条能检查分界的测试，格式为 [现行班表所写的那个整分换算到零点后分钟数,该分钟预期的整数批次]，不要自行改到相邻分钟。不能确定就用 null。
本次材料如下
{payload}"""


def read_turn(stream):
    """功能名：核验独立进程的工具使用和作答状态。
    适用条件：输入为本次 Codex 临时会话的逐行事件。
    子功能：拒绝额外工具，记录重连与协议回退，提取最终答复及一次完成事件的用量。
    不适用条件：不修理错误答案，不保留推理内容，不用进程退出码替代完成事件。
    """
    answer = None
    usage = None
    reconnects = fallbacks = 0
    for line in stream.splitlines():
        if not line.strip():
            continue
        event = loads(line)
        kind = event["type"]
        if kind == "error":
            if not event.get("message", "").startswith("Reconnecting..."):
                raise RuntimeError("unexpected_error")
            reconnects += 1
        if kind in {"item.started", "item.updated", "item.completed"}:
            item = event["item"]
            if (
                kind == "item.completed"
                and item["type"] == "error"
                and item.get("message", "").startswith(
                    "Falling back from WebSockets to HTTPS transport."
                )
            ):
                fallbacks += 1
                continue
            if item["type"] not in {"reasoning", "agent_message"}:
                raise ValueError("unexpected_tool")
            if kind == "item.completed" and item["type"] == "agent_message":
                answer = item["text"]
        if kind == "turn.failed":
            raise RuntimeError("turn_failed")
        if kind == "turn.completed":
            if usage is not None:
                raise ValueError("multiple_turns")
            usage = event["usage"]
    keys = ("input_tokens", "cached_input_tokens", "output_tokens")
    if not isinstance(usage, dict) or any(
        type(usage.get(k)) is not int or usage[k] < 0 for k in keys
    ):
        raise RuntimeError("missing_usage")
    return answer or "", {
        **{k: usage[k] for k in keys},
        "reconnects": reconnects,
        "https_fallbacks": fallbacks,
    }


def solve(executable, model, question):
    """功能名：在空目录发起一次隔离的 Codex 作答。
    适用条件：操作者明确指定已登录的本机程序和模型，允许发送这份合成试题。
    子功能：关闭命令、插件和记忆，采用只读临时会话，限时收取回答和用量。
    不适用条件：会消耗模型额度，不用于真实用户记录，不自动重试或执行候选程序。
    """
    path = Path(executable)
    if (
        not path.is_absolute()
        or not path.is_file()
        or not model
        or path.suffix.lower() in {".cmd", ".bat", ".ps1"}
    ):
        raise ValueError("executable_or_model")
    args = [
        str(path),
        "exec",
        "--ignore-user-config",
        "--ephemeral",
        "--skip-git-repo-check",
        "--json",
    ]
    for flag in ("shell_tool", "memories", "plugins", "hooks", "apps"):
        args.extend(["--disable", flag])
    args.extend(
        [
            "-c",
            "memories.generate_memories=false",
            "-c",
            'web_search="disabled"',
            "-c",
            'model_reasoning_effort="low"',
            "-s",
            "read-only",
            "-m",
            model,
            "-",
        ]
    )
    with tempfile.TemporaryDirectory() as root:
        result = subprocess.run(
            args,
            input=question.encode(),
            cwd=root,
            capture_output=True,
            timeout=360,
            check=False,
        )
    if result.returncode:
        raise RuntimeError(f"codex_exit_{result.returncode}")
    return read_turn(result.stdout.decode())
