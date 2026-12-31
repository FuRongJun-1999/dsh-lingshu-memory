"""供源码、已安装命令和冻结程序共同报告版本，构建时与项目清单对照。"""

from functools import lru_cache
from hashlib import file_digest
from pathlib import Path
import sys

VERSION = "1.1.2"


@lru_cache(maxsize=1)
def build_label():
    """功能名：提供试用反馈用的构建短号。适用条件：已完成启动核验的便携程序。
    子功能：按本批程序和资源清单原字节计算，启动窗口和工作台共用。不适用条件：不能用短号验证下载完整性或认定发行来源。
    """
    if not getattr(sys, "frozen", False):
        return "Python 版"
    manifest = Path(sys.executable).parent / "_internal" / "bundle.json"
    try:
        with manifest.open("rb") as stream:
            value = file_digest(stream, "sha256")
        return "构建 " + value.hexdigest()[:12]
    except OSError:
        return "未取得构建号"
