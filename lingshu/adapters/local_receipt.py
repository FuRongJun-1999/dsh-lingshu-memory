"""持久化本机登记和过渡回执。无业务入口或插件依赖。"""
from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check
from .durability import atomic_write_text, check_local_file


def _write(path, value):
    """功能名：保存本机回执。适用条件：持有本次操作目录的锁。
    子功能：同目录持久替换并附内容摘要。不适用条件：不提供签名。
    """
    atomic_write_text(path, canonical(dict(value=value, hash=digest(value))), durable=True)


def _read(path):
    """功能名：复查本机回执。适用条件：本机专用操作目录。
    子功能：拒绝链接、畸形与摘要变化。不适用条件：不授权访问外部目录。
    """
    check_local_file(path)
    envelope = loads(path.read_bytes())
    check(isinstance(envelope, dict) and isinstance(envelope.get("value"), dict)
          and envelope.get("hash") == digest(envelope["value"]), "integrity")
    return envelope["value"]
