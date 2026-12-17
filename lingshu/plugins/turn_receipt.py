"""核对可信本机提供的一次 Codex CLI 事件流。不会执行或回显模型的回答。"""

import re

from ..kernel import Rejected
from ..kernel.ledger import canonical, loads
from ..kernel.model import check, key, text

MAX_LOG_BYTES = 4 * 1024 * 1024


def _turn(raw):
    """功能名：从单轮事件流中提取工具结束事件和最终答复。
    适用条件：可信宿主直接给出的有限 UTF-8 JSONL，单线程、单轮、一次调用。
    子功能：核对工具起止、进度和顺序，计入已识别的重连提示，拒绝中途失败、截断和混合工具。
    不适用条件：不接受拼接会话、日志摘要或模型转述，不为日志签名。
    """
    check(type(raw) is bytes and len(raw) <= MAX_LOG_BYTES, "invalid_log")
    stream = raw.decode("utf-8-sig").split("\n")
    check(len(stream) <= 4096, "invalid_log")
    phase, call, answer = "start", None, None
    active, warnings = None, 0
    for line in stream:
        if not line.strip():
            continue
        row = loads(line)
        check(type(row) is dict and phase != "end", "invalid_log")
        label = row.get("type")
        if label == "thread.started" and phase == "start":
            check(text(row.get("thread_id"), 256), "invalid_log")
            phase = "thread"
        elif label == "turn.started" and phase == "thread":
            phase = "turn"
        elif label == "turn.completed" and phase == "turn":
            check(active is None, "invalid_log")
            phase = "end"
        elif label == "error" and phase == "turn":
            message = row.get("message")
            check(
                type(message) is str
                and re.match(r"Reconnecting\.\.\. [0-9]+/[0-9]+(?: |$)", message),
                "invalid_log",
            )
            warnings += 1
            answer = None
        else:
            check(
                phase == "turn"
                and label in ("item.started", "item.completed", "item.updated"),
                "invalid_log",
            )
            item = row.get("item")
            check(type(item) is dict, "invalid_log")
            kind = item.get("type")
            if kind == "reasoning":
                continue
            if kind == "error" and label == "item.completed":
                message = item.get("message")
                check(
                    type(message) is str
                    and message.startswith(
                        "Falling back from WebSockets to HTTPS transport."
                    ),
                    "invalid_log",
                )
                warnings += 1
                answer = None
                continue
            check(kind in ("agent_message", "mcp_tool_call"), "unexpected_tool")
            if kind == "mcp_tool_call":
                check(call is None, "multiple_calls")
                if label != "item.completed":
                    check(
                        item.get("status") == "in_progress"
                        and item.get("error") is None
                        and item.get("result") is None,
                        "failed",
                    )
                identity = tuple(
                    item.get(k) for k in ("id", "server", "tool", "arguments")
                )
                if label == "item.started":
                    check(active is None and text(item.get("id"), 256), "invalid_log")
                    active = identity
                else:
                    check(identity == active, "invalid_log")
                    if label == "item.completed":
                        active, call, answer = None, item, None
            elif label == "item.completed":
                answer = item.get("text")
    check(phase == "end", "invalid_log")
    return call, answer, warnings


def _receipt(call, tool):
    """功能名：核对本轮是否真正取回了绑定资料。
    适用条件：单轮已结束，工具名称由本机启动器提供。
    子功能：区分未调用、错工具、工具失败，要求无参数且仅返回一个文本块。
    不适用条件：不采纳模型自报的调用，不把错误或缺失当成空资料。
    """
    check(call is not None, "not_called")
    check(
        call.get("server") == "lingshu_studio"
        and call.get("tool") == tool
        and call.get("arguments") == {},
        "unexpected_tool",
    )
    result = call.get("result")
    check(
        call.get("status") == "completed"
        and call.get("error") is None
        and type(result) is dict
        and result.get("isError", False) is False
        and result.get("is_error", False) is False,
        "failed",
    )
    content = result.get("content")
    check(
        type(content) is list
        and len(content) == 1
        and type(content[0]) is dict
        and content[0].get("type") == "text"
        and type(content[0].get("text")) is str,
        "failed",
    )
    return content[0]["text"]


def _episode(report, packet, message):
    """功能名：核对一次经历答卷的有限字段。
    适用条件：本轮唯一回执已与本机重读逐字相符。
    子功能：核对登记版本、阶段、相对人物、可转述经历与两次结果，严格区分真假、数字和空值，拒绝溢出数值。
    不适用条件：不接受附加自由文字，不评价任意自然语言，不证明登记内容为真。
    """
    if packet["status"] != "recorded":
        return dict(report, status=packet["status"])
    report["status"] = "bad_answer"
    if not text(message, 8192):
        return report
    answer = loads(message)
    fields = (
        "episode",
        "stages",
        "actors",
        "execution",
        "self_claims",
        "repeat_passed",
        "comparison",
    )
    expected = {name: packet[name] for name in fields}
    expected["passed"] = packet["trial"]["passed"] if packet["trial"] else None
    if type(answer) is not dict or answer.keys() != expected.keys():
        return report
    if answer["episode"] != packet["episode"]:
        return dict(report, status="wrong_citations")
    report["cited"] = True
    try:
        encoded = canonical(answer)
    except ValueError:
        # A valid decimal exponent can overflow the JSON decoder's finite range.
        return report
    if encoded != canonical(expected):
        return dict(report, status="claim_mismatch")
    return dict(report, status="episode_checked")


def _answers(message, wanted):
    """功能名：识别六问答卷的精确字段和类型。
    适用条件：本机已经固定六个问题，只检查整轮最后一份答卷。
    子功能：要求唯一键、真假或空值，分开判定语义不符和答卷格式错误。
    不适用条件：不从自由文字中猜答案，不把数值当作真假。
    """
    if not text(message, 8192):
        return None
    try:
        answer = loads(message)
    except (Rejected, RecursionError):
        return None
    if type(answer) is not dict or answer.keys() != wanted.keys():
        return None
    if any(v is not None and type(v) is not bool for v in answer.values()):
        return None
    return answer


def resolve_questions(raw, expected, tool, *, max_bytes):
    """功能名：宿主按指定经历复核一份六问答卷，并在限定情况下返回当前登记。
    适用条件：持有人明确要求补查，当前回执由本机重读，答卷来自可信单轮日志。
    子功能：分开标记核验相符、漏查后补读和误答后校正，超预算时撤下整份资料。
    不适用条件：不重试模型，不修补错版、错人、无关问题或不完整日志，不提升原成绩。
    """
    check(type(max_bytes) is int and 256 <= max_bytes <= 65536, "budget")
    report = verify(raw, expected, tool, episode=True, questions=True)
    packet = loads(expected)
    result = dict(report, source="none", action_authorized=False)
    if packet["status"] != "recorded":
        result["material"] = packet["status"]
        if packet["status"] == "budget":
            result["required_bytes"] = packet["required_bytes"]
        return result
    source = {
        "questions_checked": "checked_reply",
        "claim_mismatch": "host_correction",
        "not_called": "host_lookup",
    }.get(report["status"])
    if not source or not report.get("answer_form"):
        return result
    resolved = dict(result, source=source, record=packet)
    size = len(canonical(resolved).encode("utf8"))
    if size > max_bytes:
        return dict(result, material="budget", required_bytes=size)
    return resolved


def verify(raw, expected, tool, *, episode=False, questions=False):
    """功能名：把一次实际调用、当前完整回执和最终引用对在一起。
    适用条件：持有人提供未经拼接的本轮日志，服务按当前账本、时间和预算重新取材。
    子功能：逐字比对回执，明确区分经历八项与六问，未调用时仍记录是否符合六问格式。
    不适用条件：不评价答复语义，不防伪造或同版重放，不承诺模型因果使用，不批准执行。
    """
    report = {"status": "invalid_log", "matched": False, "cited": False}
    try:
        call, message, warnings = _turn(raw)
        report["transport_warnings"] = warnings
        packet = loads(expected)
        answer = None
        if questions:
            check(episode, "invalid_log")
            if packet["status"] == "recorded":
                wanted = packet.get("answers")
                check(type(wanted) is dict and len(wanted) == 6, "invalid_log")
                answer = _answers(message, wanted)
                report["answer_form"] = answer is not None
        elif "answers" in packet:
            return report
        actual = _receipt(call, tool)
        if actual != expected:
            other = loads(actual)
            if (
                isinstance(other, dict)
                and other.get("head")
                and other.get("head") != packet.get("head")
            ):
                report["status"] = "stale"
            else:
                report["status"] = "mismatch"
            return report
        report["matched"] = True
        if packet["status"] == "budget":
            return dict(report, status="budget")
        if questions:
            if packet["status"] != "recorded":
                return dict(report, status=packet["status"])
            if answer is None:
                return dict(report, status="bad_answer")
            if any(answer[k] is not v for k, v in wanted.items()):
                return dict(report, status="claim_mismatch")
            return dict(report, status="questions_checked")
        if episode:
            return _episode(report, packet, message)
        rows = packet["results"]
        ids = {row["id"] for row in rows if row["status"] == "found"}
        report.update(required=len(rows), found=len(ids))
        report["status"] = "bad_answer"
        if not text(message, 131072):
            return report
        answer = loads(message)
        if (
            type(answer) is not dict
            or set(answer) != {"answer", "sources"}
            or not text(answer["answer"], 65536)
            or type(answer["sources"]) is not list
        ):
            return report
        refs = answer["sources"]
        if len(refs) != len(ids) or not all(map(key, refs)) or set(refs) != ids:
            return dict(report, status="wrong_citations")
        report["cited"] = True
        report["status"] = "checked" if packet["status"] == "complete" else "incomplete"
    except Rejected as exc:
        if str(exc) in ("not_called", "failed", "multiple_calls", "unexpected_tool"):
            report["status"] = str(exc)
    except (UnicodeError, RecursionError):
        pass
    return report
