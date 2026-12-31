"""限定本机受管助手的已知人格来源。只查看固定配置结构，不解释动态脚本。"""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
import re
import tomllib

from ..kernel.ledger import digest
from . import assistant
from .assistant_document import _yaml

IDENTITY = re.compile(
    r"(?im)^\s*(?:#{1,6}\s*(?:身份|人格|角色设定|persona|identity)\s*$|"
    r"(?:我是|我的名字是|你是|你叫|我叫|你的名字是)\s*[^，。！？\n]{1,48}(?:[，。！？\n]|$)|"
    r"(?:you are|i am|my name is|your name is)\s+(?:[A-Z][\w'-]+|[^\W\d_]+)[.,!。\s])"
)
SOUL = "@furongjun1999/dsh-soul-file"


@dataclass(frozen=True)
class Source:
    """只在本机服务进程内短暂持有。管理列表仅公开标题。"""

    kind: str
    label: str
    section: str = ""
    body: str = field(default="", repr=False)

    @property
    def fingerprint(self):
        """功能名：绑定来源与本次可见全文。适用条件：本机复查。
        子功能：位置、类型或内容变更都要求重新选择。不适用条件：不以摘要授予权限。
        """
        return digest([self.kind, self.label, self.section, self.body])


@dataclass
class Scan:
    """只表示当前可核实的来源，不推断其他进程和模型行为。"""

    sources: list[Source] = field(default_factory=list)
    uncertain: bool = False

    @property
    def token(self):
        """功能名：核对静态来源集合。适用条件：确认前后复查。
        子功能：区分无法判断、没有和已有来源。不适用条件：不代替宿主实际交付验证。
        """
        return digest([self.uncertain, sorted(s.fingerprint for s in self.sources)])

    def record(self, item):
        """功能名：合并完全相同的配置引用。适用条件：多个层次可能转引相同文件。
        子功能：按完整条目去重。不适用条件：不凭身份名判断等同。
        """
        if item not in self.sources:
            self.sources.append(item)


def read_text(path, base):
    """功能名：限制声明的文本来源。适用条件：已知本机助手目录内的普通短文本。
    子功能：拒绝别名、越界和二进制，避免打开任意绝对位置。不适用条件：不读取对话、密钥、用户记忆和任意项目。
    """
    if (
        not path.is_absolute()
        or ".." in path.parts
        or not path.is_relative_to(base)
        or path.suffix.lower() not in (".txt", ".md")
        or ":" in path.name
    ):
        raise ValueError("unknown location")
    raw = assistant._read(path)
    if raw is not None and (len(raw) > 65536 or "\0" in raw):
        raise ValueError("invalid text")
    return raw or ""


def _declared(scan, body, label):
    """功能名：识别明确身份声明。适用条件：宿主明确用于人格的文本栏。
    子功能：限定身份标题与自称行，普通纪律单独保留。不适用条件：不从聊天、工具名称或任意配置字符串提取人格。
    """
    if not isinstance(body, str):
        scan.uncertain = True
    elif IDENTITY.search(body):
        scan.record(Source("instructions", label, body=body))


def _soul(scan, home, config):
    """功能名：核实指定灵魂文件来源。适用条件：启用的已知插件。
    子功能：限定身份名、默认目录和明确指定的本机灵魂目录，空文件不算冲突。不适用条件：不遍历或加载别的身份。
    """
    ident = config.get("identity")
    if (
        not isinstance(ident, str)
        or not re.fullmatch(r"[\w. -]{1,96}", ident)
        or ident in (".", "..")
    ):
        scan.uncertain = True
        return
    folder = Path(config.get("dir") or home / "soul")
    if folder != home / "soul":
        scan.uncertain = True
        return
    body = read_text(folder / (ident + ".md"), home / "soul")
    if body.lstrip("\ufeff").strip():
        scan.record(Source("soul", "DSH 灵魂文件", "soul:" + ident, body))


def _other_server(scan, cfg, label):
    """功能名：发现额外的灵枢人格连接。适用条件：另一服务显式指定单人格实例。
    子功能：核实程序与参数，不读取该实例。不适用条件：仅有旧记忆工具或相似名称。
    """
    args = cfg.get("args")
    if (
        isinstance(args, list)
        and "--instance" in args
        and (
            Path(str(cfg.get("command", ""))).name.lower()
            in ("lingshu-mcp", "lingshu-mcp.exe")
            or any(
                isinstance(a, str) and Path(a).name == "persona_mcp.py" for a in args
            )
        )
    ):
        scan.record(Source("extra", label, section=digest([cfg.get("command"), args])))


def _rows(scan, home, rows):
    """功能名：检查 DSH 已知插件树。适用条件：已安全解析的静态配置。
    子功能：支持顶层、插入行、嵌套预设和禁用分支，忽略普通数据和本服务。不适用条件：不执行表达式和插件。
    """
    if not isinstance(rows, list):
        scan.uncertain = True
        return
    for row in rows:
        if not isinstance(row, dict):
            scan.uncertain = True
            continue
        disabled = row.get("disabled", "false")
        if disabled == "true" or row.get("enabled") == "false":
            continue
        if disabled not in ("false", ""):
            if row.get("name") == SOUL:
                scan.uncertain = True
            continue
        if "insert" in row:
            _rows(scan, home, row["insert"])
        cfg = row.get("config", {})
        if not isinstance(cfg, dict):
            continue
        name = str(row.get("name", ""))
        if name == SOUL or name.replace("\\", "/").endswith(
            "/dsh-soul-file/lib/index.js"
        ):
            _soul(scan, home, cfg)
        elif name == "@deepseek-ai/dsh-persona" or row.get("id") == "system-prompt":
            for key in ("prefix", "suffix", "personaPrefix", "personaSuffix"):
                if key in cfg:
                    _declared(scan, cfg[key], "DSH 人格设置")
        elif (
            name == "@deepseek-ai/dsh-mcp-client" and cfg.get("serverName") != "lingshu"
        ):
            _other_server(scan, cfg, "另一个灵枢服务")
        if "plugins" in cfg:
            _rows(scan, home, cfg["plugins"])


def _codex(scan, home, doc):
    """功能名：识别 Codex 用户级人格。适用条件：支持的配置文件。
    子功能：区分显式人格、普通开发约束、额外灵枢连接。不适用条件：不检查无关工作区或假设模型采用了说明。
    """
    for key in ("developer_instructions", "base_instructions"):
        if key in doc:
            _declared(scan, doc[key], "Codex 指令")
    if "model_instructions_file" in doc:
        path = Path(doc["model_instructions_file"])
        if not path.is_absolute():
            path = home / path
        if path.parent != home:
            scan.uncertain = True
        else:
            _declared(scan, read_text(path, home).lstrip("\ufeff"), "Codex 人格文件")
    for name, cfg in doc.get("mcp_servers", {}).items():
        if name != "lingshu" and isinstance(cfg, dict) and cfg.get("enabled", True):
            _other_server(scan, cfg, "另一个灵枢服务")


def detect(host, path):
    """功能名：只读核对单个受管助手。适用条件：本机接入时及每次交付前。
    子功能：按固定位置读当前有效候选来源，异常时保留已经发现的冲突。不适用条件：通用客户端无法确定时不宣称已核实。
    """
    result = Scan()
    if host not in ("dsh", "codex") or path is None:
        return Scan(uncertain=True)
    try:
        home = path.parent
        raw = assistant._read(path) or ""
        if host == "codex":
            _codex(result, home, tomllib.loads(raw.removeprefix("\ufeff")))
        else:
            if home.name == ".lingshu-plugin":
                home = home.parent
                raw = assistant._read(home / "cordis.patch.yml") or ""
            if home.parent.name == "profiles":
                home = home.parent.parent
                _rows(result, home, _yaml(raw.removeprefix("\ufeff"))[0])
                shared = assistant._read(home / "cordis.patch.yml")
                if shared:
                    _rows(result, home, _yaml(shared.removeprefix("\ufeff"))[0])
                return result
            _rows(result, home, _yaml(raw.removeprefix("\ufeff"))[0])
            configs = home / "profiles"
            assistant._directories(configs)
            if configs.exists():
                for folder in sorted(configs.iterdir()):
                    if folder.name == "node_modules" or not folder.is_dir():
                        continue
                    patch = assistant._read(folder / "cordis.patch.yml")
                    if patch:
                        _rows(result, home, _yaml(patch.removeprefix("\ufeff"))[0])
    except (OSError, ValueError, TypeError, AttributeError, RecursionError):
        result.uncertain = True
    return result


def section_digest(source):
    """功能名：匹配已授权的灵魂文件段。适用条件：固定灵魂插件的实际交付文本。
    子功能：核对名称和完整文字，只允许本轮已核对的专用段。不适用条件：不匹配项目规则或其他宿主指令。
    """
    header = "【灵魂文件 · 每轮重注入 · 不进历史、不被压缩】\n"
    return sha256(
        (source.section + "\0" + header + source.body.lstrip("\ufeff").strip() + "\n").encode()
    ).hexdigest()
