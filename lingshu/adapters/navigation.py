"""个人工作台的显示偏好。与记忆和授权分开存放。"""

from __future__ import annotations

import json
import re
from uuid import uuid4

from ..kernel.model import check
from .durability import atomic_write_text, check_local_file
from .journal import FileStore

MODES = ("personal", "partner", "work", "team")


class Navigation:
    """本机资料夹共用一项显示偏好。示例会话只保存在内存。"""

    def __init__(self, store, demo):
        """功能名：绑定显示偏好。适用条件：工作台启动。
        子功能：仅新版个人文件库支持持久化。不适用条件：指定任意存储位置。
        """
        self.disk = (
            store
            if isinstance(store, FileStore) and not demo and store.markdown
            else None
        )
        self.local = {"mode": None, "revision": None}
        self.invalid = False

    def _read(self):
        """功能名：读取显示偏好。适用条件：已持有资料夹锁。
        子功能：限制字段、枚举、长度和文件种类。不适用条件：推断岗位或者启用部件。
        """
        path = self.disk.path.with_name("studio-navigation.json")
        check_local_file(path)
        try:
            with path.open("rb") as stream:
                raw = stream.read(513)
        except FileNotFoundError:
            return self.local
        if len(raw) <= 512:
            data = json.loads(raw.decode("utf8"))
            if (
                type(data) is dict
                and set(data) == {"mode", "revision"}
                and data["mode"] in MODES
                and type(data["revision"]) is str
                and re.fullmatch("[0-9a-f]{32}", data["revision"])
            ):
                return data
        raise ValueError("navigation")

    def view(self):
        """功能名：查询显示方式。适用条件：刷新个人工作台。
        子功能：偏好损坏时保留原文件，退回本次会话。不适用条件：修复存储。
        """
        if self.disk is not None:
            try:
                with self.disk.lock:
                    return dict(self._read(), storage="workspace")
            except (OSError, ValueError, RecursionError):
                self.invalid = True
                self.disk = None
        return dict(self.local, storage="fallback" if self.invalid else "session")

    def choose(self, mode, expected):
        """功能名：切换导航。适用条件：操作者明确选择当前显示模式。
        子功能：锁内核对旧版本，原子替换偏好。不适用条件：变更工作身份、权限和记忆原件。
        """
        check(mode in MODES, "request")
        result = {"mode": mode, "revision": uuid4().hex}
        if self.disk is None:
            check(self.local["revision"] == expected, "stale_settings")
            self.local = result
            return self.view()
        with self.disk.lock:
            try:
                current = self._read()
            except (ValueError, RecursionError) as exc:
                raise OSError("navigation") from exc
            check(current["revision"] == expected, "stale_settings")
            atomic_write_text(
                self.disk.path.with_name("studio-navigation.json"),
                json.dumps(result),
                durable=False,
            )
        return dict(result, storage="workspace")
