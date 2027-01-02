"""已知人格工作库。登记归属及目录实体，不索引私人磁盘，不登记核验副本。"""
from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

from ..kernel.ledger import digest
from ..kernel.model import check, Rejected
from . import backup_paths as places, local_receipt
from .durability import ExclusiveFileLock, check_local_file
from .backup_paths import safe_id
from .persona_status import directories


def record(owner):
    """功能名：取得本机人格登记位置。适用条件：已校验的稳定人格编号。
    子功能：同一用户下多个客户端使用同一登记。不适用条件：不跨设备声称互斥。
    """
    folder = places.area() / "work"
    directories(folder)
    return folder / (safe_id(owner) + ".json")


def gate(path):
    """功能名：只在办理变更时锁住登记。适用条件：正式打开、切换和迁移。
    子功能：同一人格串行办理，副本检查不持此锁。不适用条件：不代替工作库锁。
    """
    directories(path.parent, create=True)
    return ExclusiveFileLock(path.with_suffix(".lock"))


def location(root):
    """功能名：绑定位置和现存目录实体。适用条件：已经核对的正式入口。
    子功能：同盘改名用目录实体认回，复制品不能沿用。不适用条件：不据路径猜测人格。
    """
    root = Path(root)
    check(root.is_absolute() and not root.anchor.startswith(("//", "\\\\")) and ".." not in root.parts,
          "backup_location")
    directories(root)
    st = root.stat()
    return dict(path=str(root.resolve(strict=True)), device=st.st_dev, inode=st.st_ino)


def read(path):
    """功能名：核验一份登记。适用条件：打开已知工作库或核对状态。
    子功能：拒绝坏摘要、错号、重复和非法路径。不适用条件：不把读取失败解释成可新建。
    """
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    check_local_file(path)
    value = local_receipt._read(path)
    check(set(value) == {"owner", "main", "copies", "generation", "hold"} and value["owner"] == path.stem
          and safe_id(value["generation"]) and type(value["copies"]) is list and type(value["hold"]) is dict,
          "backup_entry")
    seen = set()
    for item in (value["main"], *value["copies"]):
        check(isinstance(item, dict) and set(item) == {"path", "device", "inode"}
              and type(item["path"]) is str and type(item["device"]) is int and type(item["inode"]) is int,
              "backup_entry")
        point = Path(item["path"])
        check(point.is_absolute() and not point.anchor.startswith(("//", "\\\\")) and ".." not in point.parts
              and point not in seen, "backup_entry")
        seen.add(point)
    if value["hold"]:
        check(set(value["hold"]) == {"at", "batch", "stamp"} and safe_id(value["hold"]["batch"])
              and isinstance(value["hold"]["stamp"], str) and len(value["hold"]["stamp"]) == 64,
              "backup_entry")
    return value


def load(owner):
    """功能名：读取已知工作库。适用条件：查看、备份及恢复选择。
    子功能：必要时由调用者向人说明无法核对。不适用条件：不枚举其他用户。
    """
    return read(record(owner))


def state(item, owner):
    """功能名：说明登记可用性。适用条件：本机已经记过的位置。
    子功能：分别核对卷、路径、实体和人格标记。不适用条件：目录缺失不代表人格已销毁。
    """
    root = Path(item["path"])
    try:
        if not Path(root.anchor).is_dir():
            return "offline"
        if location(root) != item:
            return "changed"
        return "present" if places.read_owner(root) == owner else "changed"
    except FileNotFoundError:
        return "missing"
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, Rejected):
        return "unknown"


def entries(owner):
    """功能名：列出同一人格的已知本机位置。适用条件：持有人核对副本。
    子功能：主库优先，逐一报告缺失或不可访问。不适用条件：不查磁盘其他目录。
    """
    row = load(owner)
    if not row:
        return []
    return [dict(path=item["path"], primary=index == 0, frozen=index == 0 and bool(row["hold"]),
                 state=state(item, owner)) for index, item in enumerate([row["main"], *row["copies"]])]


def initial(owner, loc):
    """功能名：第一次登记。适用条件：没有新格式登记的现用或已升级工作库。
    子功能：优先核对已知的默认、恢复和先前导出来源。不适用条件：不会遍历未知自选目录。
    """
    root = Path(loc["path"])
    other = []
    default = places.default_home()
    active = places.area() / "active" / owner
    if os.path.lexists(active):
        row = local_receipt._read(active / "entry.json")
        other.append(active / safe_id(row["slot"]))
    if root != default and os.path.lexists(default / "journal.json"):
        if places.read_owner(default) == owner:
            other.append(default)
    old = places.area() / "sources" / owner
    directories(old)
    if os.path.lexists(old):
        for entry in old.iterdir():
            row = local_receipt._read(entry)
            check(row["owner"] == owner and entry.name == digest(row["path"]) + ".json", "backup_entry")
            if Path(row["path"]) != root:
                other.append(Path(row["path"]))
    current = loc
    for previous in other:
        if previous != root:
            current = location(previous)
            check(places.read_owner(previous) == owner, "backup_entry")
            break
    return dict(owner=owner, main=current, copies=[], generation=uuid4().hex, hold={})


def matches(a, b):
    """功能名：核实一处目录身份。适用条件：已读取本机登记。
    子功能：路径按本平台规则比较。不适用条件：不跟随链接或替换同名目录。
    """
    return Path(a["path"]) == Path(b["path"]) and (a["device"], a["inode"]) == (b["device"], b["inode"])


def bind(store, *, track=True):
    """功能名：正式开库登记。适用条件：核实账本后的创建、迁移、连接及重开。
    子功能：认回同卷移动，登记外部副本但不启用，阻断已有进程在切换后继续用旧授权。不适用条件：不用于隔离检查和升级排练。
    """
    owner = safe_id(store.scope.owner)
    path = record(owner)
    root = store.path.parent
    loc = location(root)
    with gate(path):
        row = read(path)
        previous = digest(row)
        if not row:
            row = initial(owner, loc)
        main = row["main"]
        if not matches(main, loc):
            # 仅当旧路径确实消失，且卷与原目录实体完全相同时才自动认回。
            if (loc["inode"] and main["device"] == loc["device"] and main["inode"] == loc["inode"]
                    and state(main, owner) == "missing"):
                row.update(main=loc, generation=uuid4().hex,
                           copies=[i for i in row["copies"] if Path(i["path"]) != Path(loc["path"])])
            else:
                check(Path(main["path"]) != Path(loc["path"]), "backup_entry")
                row["copies"] = [i for i in row["copies"] if Path(i["path"]) != Path(loc["path"])] + [loc]
        if digest(row) != previous:
            local_receipt._write(path, row)
        check(matches(row["main"], loc), "backup_duplicate")
        check(not row["hold"], "backup_frozen")
    if track:
        store.lock.authorize = Lease(path, loc, row["generation"])
    return store


class Lease:
    """每个既有正式句柄复查本机登记，不读取用户原件。"""

    def __init__(self, path, loc, generation):
        """功能名：固定当前打开的库。适用条件：已经正式登记。
        子功能：固定目录实体和本次启用代号。不适用条件：不赋予会话权限。
        """
        self.path, self.loc, self.generation = path, loc, generation

    def __call__(self):
        """功能名：核对旧进程继续打开的资格。适用条件：每次最外层取得工作库锁。
        子功能：冻结及切换后旧句柄失效。不适用条件：不视为跨机器防复制。
        """
        check(not os.path.lexists(Path(self.loc["path"]) / "v4-frozen.json"), "upgrade_frozen")
        row = read(self.path)
        check(row and matches(row["main"], self.loc) and matches(location(self.loc["path"]), self.loc),
              "backup_duplicate")
        check(not row["hold"], "backup_frozen")
        check(row["generation"] == self.generation, "history_changed")


def change(store, *, hold=None, resume=None):
    """功能名：在工作库锁内变更本机启用代号。适用条件：明确回退、冻结或取消迁移。
    子功能：旧句柄失效，恢复必须绑定原迁移批次及原件摘要。不适用条件：没有核验的异库替换。
    """
    owner = store.scope.owner
    path = record(owner)
    loc = location(store.path.parent)
    with gate(path):
        row = read(path)
        check(row and matches(row["main"], loc) and (row["hold"] or None) == resume, "history_changed")
        if hold:
            check(not resume, "backup_frozen")
        row.update(hold=hold or {}, generation=uuid4().hex)
        local_receipt._write(path, row)
    return row


def handoff(source, target, *, previous=None):
    """功能名：接续已核验的升级或回退。适用条件：上层持有升级锁、旧库已冻结，目标确认同一人格。
    子功能：转交主要工作位置，保留旧目录记录。不适用条件：不基于目录名或拷贝标记自行接管。
    """
    check(os.path.lexists(source / "v4-frozen.json"), "history_changed")
    owner = places.read_owner(source)
    check(places.read_owner(target) == owner, "scope")
    path = record(owner)
    loc, prior = location(target), location(source)
    with gate(path):
        row = read(path) or dict(owner=owner, main=prior, copies=[], generation=uuid4().hex, hold={})
        check(not row["hold"], "backup_frozen")
        if matches(row["main"], loc):
            return
        if previous is not None and matches(row["main"], location(previous)):
            check(places.read_owner(previous) == owner, "scope")
            prior = row["main"]
        check(matches(row["main"], prior), "backup_duplicate")
        copies = [i for i in row["copies"] if not matches(i, prior) and not matches(i, loc)]
        row.update(main=loc, copies=[*copies, prior], generation=uuid4().hex)
        local_receipt._write(path, row)


def observe(owner, root):
    """功能名：登记人主动核验的外部副本。适用条件：已知主库，隔离核验通过。
    子功能：只记外部来源的实际位置与实体，不激活。不适用条件：不把临时核验位置当作工作库。
    """
    path = record(owner)
    loc = location(root)
    with gate(path):
        row = read(path)
        if row and Path(row["main"]["path"]) != Path(loc["path"]):
            row["copies"] = [i for i in row["copies"] if Path(i["path"]) != Path(loc["path"])] + [loc]
            local_receipt._write(path, row)


def held():
    """功能名：列出本机暂停写入的迁移来源。适用条件：启动页可取消或核对原库。
    子功能：仅查本机登记目录。不适用条件：不探测另一台机器的使用状态。
    """
    folder = places.area() / "work"
    directories(folder)
    return [row for item in folder.glob("*.json") if (row := read(item)) and row["hold"]]
