"""Codex 本机按轮联想的固定声明。只允许绑定本机七工具中的只读 recall。"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re
import tomllib

START = "# >>> Lingshu recall v1 "
END = "# <<< Lingshu recall v1"
EVENT = "UserPromptSubmit"
RULE = """[[hooks.UserPromptSubmit]]
[[hooks.UserPromptSubmit.hooks]]
type = "mcp_tool"
server = "lingshu"
tool = "recall"
input = { cue = "${prompt}", kind = "associate" }
timeout = 3
statusMessage = "灵枢联想"
"""
GROUP = tomllib.loads(RULE)["hooks"][EVENT][0]


def _require(valid):
    """功能名：检查联想声明。适用条件：本机确认或还原设置。
    子功能：冲突时停止编辑。不适用条件：不对外返回文件和解析异常。
    """
    if not valid:
        raise ValueError("association settings conflict")


def _config(text):
    """功能名：只读 TOML。适用条件：本机设置的完整快照。
    子功能：保留文件头，拒绝类型不明的规则。不适用条件：不求值其中的命令。
    """
    doc = tomllib.loads(text.removeprefix("\ufeff"))
    hooks = doc.get("hooks", {})
    _require(isinstance(hooks, dict) and isinstance(hooks.get(EVENT, []), list)
             and isinstance(hooks.get("state", {}), dict))
    return doc, hooks


def _has_rule(groups):
    """功能名：避免同一事件重复访问。适用条件：已解析 Codex 声明。
    子功能：检查所有用户提交事件中的同名绑定。不适用条件：不改已有规则。
    """
    for group in groups:
        _require(isinstance(group, dict) and isinstance(group.get("hooks", []), list))
        for handler in group.get("hooks", []):
            _require(isinstance(handler, dict))
            if handler.get("server") == "lingshu" and handler.get("tool") == "recall":
                return True
    return False


def available(text: str, standalone: str | None = None) -> bool:
    """功能名：检查是否可以添加声明。适用条件：本机接入已建立，准备等候或执行人的选择。
    子功能：保留主动停用和既有同名设置。不适用条件：不替服务端启用宿主全局开关。
    """
    doc, hooks = _config(text)
    features = doc.get("features", {})
    _require(isinstance(features, dict))
    if features.get("hooks", features.get("codex_hooks", True)) is not True or _has_rule(hooks.get(EVENT, [])):
        return False
    if standalone:
        other = json.loads(standalone.removeprefix("\ufeff"))
        _require(isinstance(other, dict) and isinstance(other.get("hooks", {}), dict))
        if _has_rule(other.get("hooks", {}).get(EVENT, [])):
            return False
    return True


@dataclass(frozen=True)
class Approval:
    """只保存 Codex 返回的声明摘要和被批准的精确位置。"""

    key: str
    fingerprint: str
    enabled: bool | None = None

    def active(self, text, path):
        """功能名：执行前确认当前事件仍然有效。适用条件：受管声明已通过分段校验。
        子功能：认可 Codex 自己的停用选择，检查原文件和事件序号。不适用条件：不承诺外部策略一定允许执行。
        """
        doc, hooks = _config(text)
        groups = hooks[EVENT]
        features = doc.get("features", {})
        return (self.enabled is not False and isinstance(features, dict)
                and features.get("hooks", features.get("codex_hooks", True)) is True
                and self.key == f"{path}:user_prompt_submit:{len(groups)-1}:0"
                and not _has_rule(groups[:-1]))

    def append(self, text: str) -> str:
        """功能名：向已验证的受管连接附加已批准的只读声明。适用条件：本机持有人明确允许。
        子功能：核对序号、原有规则和信任范围，保留原文与行尾。不适用条件：不信任任意命令、通配符或已有未批准的内容。
        """
        _, hooks = _config(text)
        groups = hooks.get(EVENT, [])
        _require(re.fullmatch(r"sha256:[0-9a-f]{64}", self.fingerprint)
                 and self.key.endswith(f"config.toml:user_prompt_submit:{len(groups)}:0")
                 and self.key not in hooks.get("state", {}) and not _has_rule(groups))
        nl = "\r\n" if "\r\n" in text else "\n"
        prefix = "" if text.endswith("\n") else nl
        payload = RULE + "[hooks.state." + json.dumps(self.key, ensure_ascii=False) + "]\n"
        payload += 'trusted_hash = "' + self.fingerprint + '"\n'
        label = "join " if prefix else "keep "
        marker = START + label + sha256(payload.encode()).hexdigest() + "\n"
        state = dict(trusted_hash=self.fingerprint)
        if self.enabled is not None:
            _require(type(self.enabled) is bool)
            # Codex 原生停用只在自己的 state 表末尾加这一行。服务刷新也要保留。
            payload += "enabled = " + json.dumps(self.enabled) + "\n"
            state["enabled"] = self.enabled
        updated = text + prefix + (marker + payload + END + "\n").replace("\n", nl)
        _, actual = _config(updated)
        _require(actual[EVENT] == [*groups, GROUP]
                 and actual["state"][self.key] == state)
        return updated


def approved(text: str, path, fingerprint: str) -> Approval:
    """功能名：定位本次许可。适用条件：目标快照未变并取到原生声明摘要。
    子功能：按目标文件实际序号限定到一个事件。不适用条件：不接收模型或浏览器提供的路径与摘要。
    """
    _, hooks = _config(text)
    return Approval(f'{path}:user_prompt_submit:{len(hooks.get(EVENT, []))}:0', fingerprint)


def split(text: str) -> tuple[str, Approval | None]:
    """功能名：核对并分离工作台写入的声明。适用条件：保存或移除受管连接。
    子功能：验证标记、事件、原文和唯一信任项，逐项比较还原前后的其他设置。不适用条件：不删除别人追加的配置。
    """
    if START not in text:
        return text, None
    _require(text.count(START) == text.count(END) == 1)
    before, _, rest = text.partition(START)
    label, _, section = rest.partition("\n")
    raw, _, after = section.partition(END)
    nl = "\r\n" if after.startswith("\r\n") else "\n"
    _require(after.startswith(nl) and (not before or before.endswith(nl)))
    payload = raw.replace("\r\n", "\n")
    kind, _, checksum = label.rstrip("\r").partition(" ")
    original = re.sub(r"enabled = (?:true|false)\n\Z", "", payload)
    _require(kind in ("join", "keep") and payload.startswith(RULE)
             and sha256(original.encode()).hexdigest() == checksum)
    if kind == "join" and after == nl:
        before = before[:-len(nl)]
    base = before + after[len(nl):]
    prior, _ = _config(base)
    actual, hooks = _config(text)
    _, portion = _config(payload)
    _require(list(portion) == [EVENT, "state"] and portion[EVENT] == [GROUP] and len(portion["state"]) == 1)
    key, = portion["state"]
    state = portion["state"][key]
    _require(isinstance(state, dict) and set(state) <= {"trusted_hash", "enabled"}
             and isinstance(state.get("trusted_hash"), str) and type(state.get("enabled", True)) is bool)
    approval = Approval(key, state["trusted_hash"], state.get("enabled"))
    _require(hooks.get("state", {}).pop(key, None) == state and hooks.get(EVENT) and hooks[EVENT].pop() == GROUP)
    for name in ("state", EVENT):
        if not hooks[name] and name not in prior.get("hooks", {}):
            del hooks[name]
    if not hooks and "hooks" not in prior:
        del actual["hooks"]
    _require(actual == prior)
    return base, approval
