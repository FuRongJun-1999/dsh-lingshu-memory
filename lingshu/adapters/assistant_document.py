"""只编辑灵枢生成的一段文本。宿主的其余设置不重排、不执行、不返回前端。"""
from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
import json
import re
import tomllib

from . import codex_prompt


CLIENT = "@deepseek-ai/dsh-mcp-client"
ROW = "lingshu-mcp"
BEGIN = "# >>> Lingshu MCP v1 "
BLOCK = re.compile(re.escape(BEGIN) + r"(new|keep|join|inline) ([0-9a-f]{64})(\r?\n)")
INLINE = re.compile(r"""(?m)^[ \t]*(?:mcp_servers|"mcp_servers"|'mcp_servers')[ \t]*=[ \t]*\{""")


def _require(valid):
    """功能名：检查可编辑性。适用条件：已读取助手设置。
    子功能：对冲突统一报错。不适用条件：不回显原文件或解析细节。
    """
    if not valid:
        raise ValueError("settings conflict")


def _yaml(text):
    """功能名：读取 DSH 补丁结构。适用条件：单个 YAML 序列。
    子功能：只取节点文本和插入位置，拒绝重复键、别名复用或循环。不适用条件：不构造自定义类型，不求值表达式。
    """
    import yaml

    seen = set()

    def visit(node):
        """功能名：读取节点。适用条件：有界无环语法树。
        子功能：保留键、序列和标量。不适用条件：不解析标量类型。
        """
        _require(node not in seen and len(seen) < 50000)
        seen.add(node)
        if isinstance(node, yaml.ScalarNode):
            return node.value
        if isinstance(node, yaml.SequenceNode):
            return [visit(item) for item in node.value]
        result = {}
        for key, value in node.value:
            _require(isinstance(key, yaml.ScalarNode) and key.value not in result)
            result[key.value] = visit(value)
        return result

    try:
        root = yaml.compose(text, Loader=yaml.BaseLoader)
    except yaml.YAMLError:
        raise ValueError("invalid patch") from None
    if root is None:
        return [], 0, False
    _require(isinstance(root, yaml.SequenceNode))
    return visit(root), root.start_mark.index, root.flow_style


def _reserved(row):
    """功能名：识别已用名称。适用条件：DSH 补丁或插件条目。
    子功能：同时识别静态客户端、管理器、嵌套插入和同名行。不适用条件：不推算运行时动态注册。
    """
    if isinstance(row, list):
        return any(_reserved(item) for item in row)
    if not isinstance(row, dict):
        return False
    servers = row.get("servers")
    return (row.get("id") == ROW or row.get("serverName") == "lingshu"
            or isinstance(servers, dict) and "lingshu" in servers
            or any(_reserved(item) for item in row.values()))


def check_profile(text):
    """功能名：核对已有 DSH 配置。适用条件：独立启动组合的补丁。
    子功能：发现同名服务立即停止。不适用条件：不编辑组合自己的文件。
    """
    rows, _, _ = _yaml(text.removeprefix("\ufeff"))
    _require(not _reserved(rows))


def _row(entry):
    """功能名：生成 DSH 插件行。适用条件：现有标准命令与参数。
    子功能：固定服务名和传输方式。不适用条件：不生成其他插件、权限或凭据。
    """
    args = entry.get("args")
    name = CLIENT
    if isinstance(args, list) and len(args) >= 4 and args[-4] == "--dsh-adapter":
        name = args[-3]
        _require(isinstance(name, str) and name.startswith("file:///")
                 and name.endswith("/dsh_chat.mjs") and not any(c in name for c in "?#\\"))
    return {"insert": [dict(id=ROW, name=name, config=dict(serverName="lingshu", transport="stdio", **entry))]}


def _parse(host, text):
    """功能名：查找唯一服务。适用条件：当前助手的完整设置。
    子功能：提取启动配置，检查名称冲突并确定安全插入点。不适用条件：不接管其他程序或管理器的设置。
    """
    body = text.removeprefix("\ufeff")
    if host == "codex":
        servers = tomllib.loads(body).get("mcp_servers", {})
        _require(isinstance(servers, dict))
        return servers.get("lingshu"), len(text), False
    rows, offset, flow = _yaml(body)
    entry = None
    for item in rows:
        _require(isinstance(item, dict))
        if _reserved(item):
            inserted = item.get("insert")
            _require(entry is None and isinstance(inserted, list) and len(inserted) == 1)
            config = inserted[0].get("config") if isinstance(inserted[0], dict) else None
            _require(isinstance(config, dict))
            entry = {"command": config.get("command"), "args": config.get("args")}
            _require(item == _row(entry))
    if flow:
        _require(body[offset:offset+1] == "[")
        at = offset + 1
    else:
        at = body.rfind("\n", 0, offset) + 1
        _require(not body[at:offset])
    return entry, at + len(text) - len(body), flow


def _payload(host, entry, flow, newline, inline=False):
    """功能名：生成可逆服务片段。适用条件：已核对根节点的设置。
    子功能：支持 TOML、YAML 块序列和行内序列，保持换行风格。不适用条件：不格式化已有内容。
    """
    if host == "codex":
        command = "command = " + json.dumps(entry["command"], ensure_ascii=False)
        args = "args = " + json.dumps(entry["args"], ensure_ascii=False)
        if inline:
            return "lingshu = { " + command + ", " + args + " }"
        lines = ["[mcp_servers.lingshu]", command, args]
    else:
        row = json.dumps(_row(entry), ensure_ascii=False)
        lines = [row + "," if flow else "- " + row]
    return newline.join(lines) + newline


def _checksum(kind, payload):
    """功能名：核对受管内容。适用条件：助手保存时可能统一行尾。
    子功能：仅对受管行计算规范摘要。不适用条件：不认证文件来源。
    """
    return sha256((kind + payload.replace("\r\n", "\n")).encode()).hexdigest()


def _dsh_end(text, at, flow):
    """功能名：定位 DSH 重排后的受管行。适用条件：已核对唯一插入项和规范摘要。
    子功能：只取紧邻标记的顶层映射，按 YAML 事件保留下一行、注释及其他插件。
    不适用条件：不构造对象，不接管有标签、锚点、非字符串值或内部批注的条目。
    """
    import yaml

    depth = 0
    end = None
    resolver = yaml.resolver.Resolver()
    for event in yaml.parse(text, Loader=yaml.BaseLoader):
        start, stop = event.start_mark.index, event.end_mark.index
        if end is None and start >= at and isinstance(event, yaml.MappingStartEvent):
            prefix = r" *" if flow else r"-(?: +| *\r?\n +)"
            _require(depth == 1 and re.fullmatch(prefix, text[at:start]))
            end = start
        if end is not None:
            _require(not getattr(event, "tag", None) and not getattr(event, "anchor", None))
            if isinstance(event, yaml.ScalarEvent):
                _require(resolver.resolve(yaml.ScalarNode, event.value, event.implicit) == "tag:yaml.org,2002:str")
            # 块式结束事件可能越过空行或后续注释，只取最后一个实际符号。
            if stop > start:
                _require("#" not in text[end:start])
                end = stop
        if isinstance(event, (yaml.MappingStartEvent, yaml.SequenceStartEvent)):
            depth += 1
        elif isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
            depth -= 1
            if end is not None and depth == 1:
                suffix = r"[ \t]*(?:,[ \t]*(?:\r?\n)?|\r?\n|(?=\]))" if flow else r"[ \t]*(?:\r?\n|\Z)"
                tail = re.compile(suffix).match(text, end)
                _require(tail)
                return tail.end()
    raise ValueError("settings conflict")


@dataclass(frozen=True)
class Document:
    base: str | None
    entry: dict | None
    managed: bool = False
    approval: codex_prompt.Approval | None = None

    def insert(self, host, entry):
        """功能名：安装或替换服务片段。适用条件：无同名冲突的旧文档。
        子功能：标记分隔换行与新建文件，支持逐字还原。不适用条件：不保存旧设置副本。
        """
        if self.approval:
            _require(host == "codex" and self.managed)
            return self.approval.append(replace(self, approval=None).insert(host, entry))
        text = self.base or ""
        other, at, flow = _parse(host, text)
        _require(other is None)
        newline = "\r\n" if "\r\n" in text else "\n"
        if host == "codex":
            body = text.removeprefix("\ufeff")
            inline = INLINE.search(body)
            if inline:
                # TOML 行内表不能在文件末尾扩展。把服务放在表头，其他键原样保留。
                payload = _payload(host, entry, flow, newline, inline=True)
                marker = BEGIN + "inline " + _checksum("inline", payload) + newline
                comma = "," if tomllib.loads(body).get("mcp_servers") else ""
                return (text[:len(text)-len(body)] + body[:inline.start()] + marker + inline.group()
                        + payload + comma + body[inline.end():])
        join = bool(text[:at].removeprefix("\ufeff")) and not text[:at].endswith("\n")
        kind = "join" if join else "new" if self.base is None else "keep"
        payload = _payload(host, entry, flow, newline)
        digest = _checksum(kind, payload)
        marker = BEGIN + kind + " " + digest + newline
        return text[:at] + (newline if join else "") + marker + payload + text[at:]


def inspect(host, text):
    """功能名：核验受管片段。适用条件：新增、替换或移除前后。
    子功能：重建规范片段并复核去除后的原文件，保留后来新增的其他设置。不适用条件：不删除被修改的内容。
    """
    if text is None:
        return Document(None, None)
    if host == "codex":
        original, approval = codex_prompt.split(text)
        if approval:
            doc = inspect(host, original)
            if doc.entry is None:
                # 宿主自己删除 MCP 行后留下原受管事件。再次连接要重新征得许可。
                return Document(doc.base or None, None)
            _require(doc.managed)
            return replace(doc, approval=approval)
    entry, _, flow = _parse(host, text)
    if BEGIN not in text:
        return Document(text, entry)
    match = BLOCK.search(text)
    _require(match and text.count(BEGIN) == 1)
    kind, digest, newline = match.groups()
    before = text[:match.start()]
    # DSH 在行内序列中给标记和条目一起加缩进。
    indented = host == "dsh" and flow and before.endswith(" ")
    if indented:
        before = before.rstrip(" ")
    _require(not before.removeprefix("\ufeff") or before.endswith(newline))
    if entry is None and kind == "inline" and host == "codex" and INLINE.match(text, match.end()):
        # Codex 主动移除行内服务时留下表前注释。仅在重新接入时替换该注释。
        base = before + text[match.end():]
        _require(tomllib.loads(base.removeprefix("\ufeff")) == tomllib.loads(text.removeprefix("\ufeff")))
        return Document(base, None)
    _require(isinstance(entry, dict) and set(entry) == {"command", "args"}
             and isinstance(entry["command"], str) and isinstance(entry["args"], list)
             and all(isinstance(arg, str) for arg in entry["args"]))
    # 不用文件尾作边界。Codex 保存其他服务时可能会将新表插在尾部注释之前。
    payload = _payload(host, entry, flow, newline, inline=kind == "inline")
    _require(_checksum(kind, payload) == digest)
    at = match.end()
    if kind == "inline":
        inline = INLINE.match(text, at)
        _require(host == "codex" and inline)
        before += inline.group()
        at = inline.end()
    if text.startswith(payload, at):
        end = at + len(payload)
    else:
        _require(host == "dsh")
        end = _dsh_end(text, at, flow)
    after = text[end:]
    if kind == "inline":
        after = after.removeprefix(",")
    elif kind == "join":
        _require(before.endswith(newline))
        if not after or (flow and not indented):
            before = before[:-len(newline)]
    base = before + after
    _require(_parse(host, base)[0] is None)
    if host == "codex":
        current = tomllib.loads(text.removeprefix("\ufeff"))
        remainder = tomllib.loads(base.removeprefix("\ufeff"))
        current["mcp_servers"].pop("lingshu")
        remainder.setdefault("mcp_servers", {})
        _require(current == remainder)
    return Document(None if kind == "new" and not base else base, entry, True)
