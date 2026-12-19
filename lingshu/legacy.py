"""只读核对单份已授权的 DSH 会话副本。不会发现、导入或执行历史内容。"""

import argparse
import json
from pathlib import Path

LIMIT = 32 * 1024 * 1024


def _unique(pairs):
    """功能名：核对字段。适用条件：JSON 对象。子功能：拒绝重名。不适用条件：不认证来源。"""
    if len(dict(pairs)) != len(pairs):
        raise ValueError
    return dict(pairs)


def _text(content):
    """功能名：提取显示文本。适用条件：已知消息。子功能：整条检查。不适用条件：不展示工具与内部记录。"""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return None
    lines = []
    for block in content:
        if isinstance(block, str):
            lines.append(block)
        elif (
            isinstance(block, dict)
            and block.get("type") in ("text", "input-text")
            and isinstance(block.get("text"), str)
        ):
            lines.append(block["text"])
        else:
            return None
    return "\n".join(lines)


def inspect(path, query=None):
    """功能名：预检或回读单会话。
    适用条件：持有人明确指定可读、已核对撤回范围的 UTF-8 副本。
    子功能：严格核对会话头、顺序与文本块，保留原行号，默认仅返回计数。
    不适用条件：不读取私库策略、压缩包、要点导出或第二会话，不推断未知角色。
    """
    if (
        not path.is_file()
        or path.is_symlink()
        or (query is not None and not query.strip())
    ):
        raise ValueError
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError
    session = None
    last = -1
    counts = {"user": 0, "assistant": 0, "omitted": 0}
    hits = []
    for line, raw in enumerate(data.decode("utf-8-sig").split("\n"), 1):
        if not raw.strip():
            continue
        row = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(row, dict):
            raise ValueError
        kind = row.get("type")
        if session is None:
            session = row.get("id")
            if kind != "session" or not isinstance(session, str) or not session.strip():
                raise ValueError
            continue
        if kind == "session" or any(
            row.get(k, session) != session
            for k in ("session", "session_id", "sessionId")
        ):
            raise ValueError
        seq = row.get("seq")
        if seq is not None:
            if type(seq) is not int or seq <= last:
                raise ValueError
            last = seq
        if kind not in ("user/message", "assistant/message") or seq is None:
            counts["omitted"] += 1
            continue
        role = kind.split("/")[0]
        msg = row.get("data")
        if role == "assistant" and isinstance(msg, dict):
            msg = msg.get("message")
        body = _text(msg.get("content")) if isinstance(msg, dict) else None
        if not body:
            counts["omitted"] += 1
            continue
        counts[role] += 1
        if query and query in body:
            hits.append(dict(line=line, seq=seq, role=role, text=body))
    if session is None:
        raise ValueError
    return {"counts": counts, "hits": hits}


def main():
    """功能名：本机预检。适用条件：单份副本。子功能：转义控制字符。不适用条件：不向工作台写入。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="已获准的单会话 JSONL 副本")
    parser.add_argument("--find", help="显示含此字面的原话，留意终端记录")
    args = parser.parse_args()
    try:
        result = inspect(args.file, args.find)
        encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
        encoded.encode("utf8")
    except (OSError, ValueError, RecursionError):
        parser.error("无法核对，检查文件格式、会话头、序号及 32 MiB 上限。未导入。")
    print(encoded)


if __name__ == "__main__":
    main()
