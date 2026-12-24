"""旧节点头与事件行共用的严格解码器。只接收已取得的字节，不访问文件。"""

import json
import re

from .model import check


def _object(pairs):
    """功能名：还原单个对象。适用条件：键值对仍保留原始次序。子功能：建表并拒绝重名。不适用条件：不认证来源。"""
    obj = dict(pairs)
    check(len(obj) == len(pairs), "duplicate")
    return obj


def decode(raw: str):
    """功能名：复核旧图的一项 JSON 值。
    适用条件：调用者已经按副本编码读出文本，可来自表头、清单或逐行记录。
    子功能：拒绝重复键，并复查非有限数和无法编码的孤立代理码。
    不适用条件：不判断该值符合哪种业务字段，也不执行正文。
    """
    obj = json.loads(raw, object_pairs_hook=_object)
    json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
    return obj


def field_lines(raw):
    """功能名：按旧节点逐行还原头部。适用条件：UTF-8 和 JSON 单行字段。
    子功能：只解析首个完整闭合头，保留空值，拒绝重复键、非标准值和未闭合头。
    不适用条件：把异常值猜作文本、读取正文或打开字段指向的文件。
    """
    front, sep, _ = raw.replace(b"\r\n", b"\n").partition(b"\n---\n")
    check(sep, "header")
    lines = front.decode("utf-8-sig").split("\n")
    check(len(lines) > 1 and lines[0] == "---", "header")
    values = {}
    for line in lines[1:]:
        name, colon, value = line.partition(":")
        check(colon and name.strip() == name and name and name not in values, "field")
        values[name] = value
    return values


def parse_header(raw):
    """功能名：严格读取旧节点头。适用条件：完整原件或包含完整头的前缀。
    子功能：逐个复核所有值，拒绝任何不可表示项。不适用条件：修复或替换原值。
    """
    return {k: decode(v) for k, v in field_lines(raw).items()}


def content(raw):
    """功能名：分离展示正文。适用条件：已解析旧头部的完整原件。
    子功能：只移除头部分隔，保留正文换行。不适用条件：据此重写原件。
    """
    sep = re.search(rb"\r?\n---\r?\n", raw)
    check(sep is not None, "header")
    return raw[sep.end() :].decode("utf8")
