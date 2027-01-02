"""管理列表所需的标识、已确认版本和非正文连接状态。"""

import re
from datetime import datetime, timezone

from ..kernel.model import Rejected
from . import profiles
from .instance import catalog
from .backup_paths import safe_id as safe_id
from .revisions import Versions


def moment():
    """功能名：记录建库时间。适用条件：独立创建或归档。
    子功能：使用可比较的 UTC 时间。不适用条件：不作为人格标识。
    """
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def active_profile(store):
    """功能名：取生效版本。适用条件：本机持有人已打开目标实例。
    子功能：重验确认来源和固定约束。不适用条件：不取未批稿。
    """
    with catalog(store) as db:
        return profiles.current(Versions.read(db), store.scope.owner)


def suggested(prompt):
    """功能名：显示已有实例的名称。适用条件：没有独立名称的早期库。
    子功能：只取身份开头作为本机显示名。不适用条件：名字不用于识别或授权。
    """
    match = re.search(r"(?m)^(?:我是|我的名字是)([^，。！？、\r\n]{1,32})", prompt)
    return match[1].strip() if match else "我的灵枢"


def connections(root, version=None):
    """功能名：核对当前助手的实际归属。适用条件：本机管理页。
    子功能：比对配置中受管目标的文件实体。不适用条件：不能由配置推定远端已经收到人格。
    """
    result = []
    for host in ("dsh", "codex"):
        try:
            from .persona_access import entries

            for entry in entries(root, host):
                result.append(entry.summary(version))
        except (ValueError, RecursionError, RuntimeError, Rejected, OSError):
            result.append(dict(host=host, unknown=True, label="无法检查"))
    return result
