"""本机持有人管理已打开的实例和从这里创建的其他人格。路径从不经网页传入。"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from time import monotonic

from ..kernel.ledger import digest
from ..kernel.model import Rejected, check, text
from . import assistant, profiles, transition
from .durability import check_directory
from .instance import catalog, open_instance
from .revisions import Versions


def safe_id(value):
    """功能名：限定内部标识。适用条件：选择已登记的人格或备份。
    子功能：仅接受本机生成的十六进制编号。不适用条件：名称、相对路径和外来目录。
    """
    check(type(value) is str and re.fullmatch("[0-9a-f]{32}", value), "selection")
    return value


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


class Directory:
    """每个本机工作台只有一个入口目录。仅存创建信息，正文与身份只在各自实例内。"""

    def __init__(self, store):
        """功能名：建立本地管理边界。适用条件：当前持有人工作台打开了正式实例。
        子功能：按原库标识分隔管理目录，不创建文件。不适用条件：练习、旧库或远端工具。
        """
        self.anchor = store
        root = store.path.parent
        self.folder = root.with_name(root.name + ".personas") / safe_id(
            store.scope.owner
        )
        self.members = self.folder / "members"
        self.offers = {}
        self.webs = {}

    def offer(self, action, value):
        """功能名：生成一次人工预览。适用条件：持有人页面已得到实际变化。
        子功能：限时绑定动作、目标、全文与版本摘要。不适用条件：不保存用户原文或接受工具代批。
        """
        token = token_hex(16)
        now = monotonic()
        self.offers = {k: v for k, v in list(self.offers.items())[-15:] if v[0] > now}
        self.offers[token] = (now + 900, action, digest(value))
        return token

    def accept(self, action, value, data):
        """功能名：核对持有人看到的预览。适用条件：同一个工作台确认。
        子功能：复查时限、完整内容与目标，用后立即失效。不适用条件：错版或重放。
        """
        entry = self.offers.pop(safe_id(data.get("stamp")), None)
        check(
            data.get("confirmed") is True
            and entry
            and entry[0] > monotonic()
            and entry[1:] == (action, digest(value)),
            "stale_snapshot",
        )

    def member(self, ident):
        """功能名：读取单一登记。适用条件：在当前已打开的家目录中查找。
        子功能：只读固定位置并比对创建者和人格标识。不适用条件：不打开任意本机文件。
        """
        path = self.members / safe_id(ident)
        assistant._directories(path)
        check_directory(path)
        row = transition._read(path / "entry.json")
        check(
            set(row) == {"parent", "id", "name", "created", "origin"}
            and row["parent"] == self.anchor.scope.owner
            and row["id"] == ident
            and text(row["name"], 64)
            and row["origin"] in ("创建", "继承", "导入"),
            "integrity",
        )
        return row

    def get(self, ident):
        """功能名：按编号选择实例。适用条件：持有人已经打开该管理目录。
        子功能：仅允许原入口及同组已登记的正式库，核对账本所有者。不适用条件：不按名字合并。
        """
        if ident == self.anchor.scope.owner:
            return self.anchor
        self.member(ident)
        store = open_instance(self.members / ident / "instance")
        check(store.scope.owner == ident, "scope")
        return store

    def list(self, selected):
        """功能名：列出已登记的独立人格。适用条件：本机管理页。
        子功能：只返回显示名、版本、助手和状态，损坏项单独提示。不适用条件：不列记忆正文或配置路径。
        """
        owner = self.anchor.scope.owner
        ids = [owner]
        if os.path.lexists(self.members):
            assistant._directories(self.members)
            ids += sorted(
                p.name
                for p in self.members.iterdir()
                if re.fullmatch("[a-f0-9]{32}", p.name)
            )
        rows = []
        for ident in ids:
            try:
                store = self.get(ident)
                current = active_profile(store)
                info = (
                    dict(
                        id=ident,
                        origin="原实例",
                        name=suggested(current["prompt"]),
                        created=current["at"],
                    )
                    if ident == owner
                    else self.member(ident)
                )
                info.pop("parent", None)
                rows.append(
                    dict(
                        info,
                        confirmed=current["confirmed"],
                        version=current["version"],
                        connections=connections(store.path.parent, current["version"]),
                    )
                )
            except (ValueError, KeyError, RuntimeError, Rejected, OSError):
                rows.append(dict(id=ident, unavailable=True, name="暂时无法打开"))
        return dict(selected=selected, items=rows)

    def info(self, ident):
        """功能名：持有人查看已登记人格。适用条件：明确选择了列表中的一项。
        子功能：只读正式提示、统计和版本，不读取聊天正文。不适用条件：不可查询任意目录。
        """
        store = self.get(ident)
        with catalog(store) as db:
            current = profiles.current(Versions.read(db), ident)
            mode = db.execute("SELECT mode FROM persona").fetchone()[0]
            jobs = db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            saved = db.execute(
                "SELECT COUNT(*) FROM requests WHERE state='saved'"
            ).fetchone()[0]
            pending = db.execute(
                "SELECT COUNT(*) FROM requests WHERE state='pending'"
            ).fetchone()[0]
        return dict(
            active=current,
            archived=os.path.lexists(store.path.parent / "persona-original.json"),
            core=profiles.CORE,
            mode=mode,
            jobs=jobs,
            saved=saved,
            pending=pending,
        )

    def create(self, name, prompt, *, origin="创建", prepare=None, publish=None):
        """功能名：确认后建立独立人格。适用条件：本机已核对整份预览。
        子功能：临时建库、人类确认、可选整理旧资料，复查后整体登记。不适用条件：不继承其他库的权限、资料或工作身份。
        """
        from ..persona import Persona

        check(
            text(name, 64)
            and name == name.strip()
            and "\n" not in name
            and "\r" not in name,
            "selection",
        )
        check(not profiles.review(prompt)["conflicts"], "profile_conflict")
        assistant._directories(self.members, create=True)
        with TemporaryDirectory(dir=self.folder, prefix="draft-") as tmp:
            slot = Path(tmp) / "member"
            store = open_instance(slot / "instance", create=True)
            host = Persona(store)
            data = dict(
                source="import" if origin != "创建" else "edit",
                prompt=prompt,
                expected=active_profile(store)["version"],
            )
            preview = host.local("profile_preview", data)
            host.local(
                "profile_confirm", dict(data, stamp=preview["stamp"], confirmed=True)
            )
            if prepare:
                prepare(host)
            check(active_profile(store)["prompt"] == prompt, "integrity")
            ident = safe_id(store.scope.owner)
            entry = dict(
                id=ident,
                name=name,
                created=moment(),
                origin=origin,
                parent=self.anchor.scope.owner,
            )
            transition._write(slot / "entry.json", entry)
            check(not os.path.lexists(self.members / ident), "selection")
            final = self.members / ident
            slot.rename(final)
            if publish:
                try:
                    publish(final / "instance")
                except Exception:
                    # 只退回本次尚未公布的临时库。保留任何并发替换的外部目录。
                    if (
                        self.member(ident) == entry
                        and self.get(ident).scope == store.scope
                    ):
                        final.rename(slot)
                    raise
        return ident

    def request(self, current, data):
        """功能名：本机人格管理入口。适用条件：工作台已验证会话和配置版本。
        子功能：管理选择、预览、新建和同人格备份恢复。不适用条件：不经 MCP 公开。
        """
        from . import persona_backups

        check(type(data) is dict and type(data.get("action")) is str, "arguments")
        action = data["action"]
        ident = current.scope.owner
        if action in ("share_list", "share_preview", "share"):
            from . import persona_share

            return persona_share.request(self, current, data)
        if action == "launch" and set(data) == {"action", "id", "host"}:
            from . import persona_launch

            return persona_launch.launch(self, self.get(data["id"]), data["host"])
        if action == "detach" and set(data) == {"action", "key", "confirmed"}:
            from . import persona_access, persona_launch

            check(data["confirmed"] is True, "arguments")
            return persona_launch.disconnect(
                self, persona_access.find(current.path.parent, data["key"])
            )
        if action in (
            "connections",
            "conflict",
            "defer",
            "private",
            "use",
            "inherit_form",
            "inherit_preview",
            "inherit",
        ):
            from . import persona_choices

            return persona_choices.request(self, current, data)
        if action in ("import_form", "import_preview", "import", "original"):
            from . import persona_inherit

            if action == "original":
                check(set(data) == {"action"}, "arguments")
                return persona_inherit.archive(current)
            return persona_inherit.handle(self, current, None, None, None, data)
        if action == "list" and len(data) == 1:
            return self.list(ident)
        if action == "info" and set(data) == {"action", "id"}:
            return self.info(data["id"])
        if action == "open" and set(data) == {"action", "id"}:
            return dict(open=self.get(data["id"]).scope.owner)
        if action in ("create_preview", "create"):
            check(
                set(data)
                == {"action", "name", "prompt"}
                | ({"stamp", "confirmed"} if action == "create" else set()),
                "arguments",
            )
            name, prompt = data["name"], data["prompt"]
            check(
                text(name, 64)
                and name == name.strip()
                and not re.search(r"[\r\n]", name),
                "selection",
            )
            review = profiles.review(prompt)
            value = [ident, name, prompt, profiles.CORE]
            if action == "create_preview":
                return dict(
                    name=name,
                    prompt=prompt,
                    review=review,
                    core=profiles.CORE,
                    stamp=self.offer("create", value),
                )
            self.accept("create", value, data)
            return dict(open=self.create(name, prompt))
        if action in ("history", "backup", "restore_preview", "restore"):
            return persona_backups.request(self, current, data)
        raise Rejected("arguments")
