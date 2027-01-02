"""仅用于本机管理的交付记录。文件内容、明文标题、恢复材料和授权不入记录。"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
from tempfile import TemporaryFile

from ..kernel.model import check
from . import backup_places as places, backup_seal as seal, backup_scratch as scratch, transition
from .durability import check_local_file, fsync_dir
from .persona_catalog import safe_id, moment
from .persona_status import directories


PHRASES = {
    "ready": "导出时核验通过",
    "tested": "已经试恢复核验",
    "resume": "原批次还未交付完整，可重新核验并继续",
    "verify": "文件已写出，需要重新核验",
    "incomplete": "文件不齐。请保留已有文件并重新备份",
    "offline": "存放位置暂时不可用，请接回设备再核对",
    "changed": "文件已变化或移走，请重新选择原先配套的文件",
    "unknown": "暂时无法核对。请保留原件，可从文件恢复中重新选择",
}


def folder(owner):
    """功能名：确定本机历史位置。适用条件：已确认当前库编号。
    子功能：每个人格独立，不扫描外部目录。不适用条件：不保存授权。
    """
    path = places.area() / "deliveries" / safe_id(owner)
    directories(path)
    return path


def mark(path):
    """功能名：核实本次交付实物。适用条件：独占写完或用户要求重新核对。
    子功能：比对实体、长度和完整摘要。不适用条件：不写入文件内容。
    """
    with seal.reader(path) as stream:
        stat = os.fstat(stream.fileno())
        check(stat.st_ino > 0, "backup_location")
        signature = hashlib.file_digest(stream, "sha256").hexdigest()
    check(os.path.samestat(stat, path.lstat()), "backup_location")
    return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, signature]


def prepare(source, part):
    """功能名：准备目标盘的密封文件。适用条件：内部备份已完整核验。
    子功能：独占写入并逐字节核对，原件保留至收尾。不适用条件：不覆盖任何已有文件。
    """
    with seal.reader(source) as data, seal.writer(part) as output:
        shutil.copyfileobj(data, output, seal.BUFFER)
        output.flush()
        os.fsync(output.fileno())
        stat = os.fstat(output.fileno())
        data.seek(0)
        expected = hashlib.file_digest(data, "sha256").hexdigest()
    check(os.path.samestat(stat, part.lstat()) and mark(part)[-1] == expected, "backup_delivery")
    fsync_dir(part.parent)


def publish(part, path, created=None):
    """功能名：无覆盖地交付单个准备件。适用条件：同目录文件，已核对本批实体。
    子功能：同步并读回目标。不适用条件：不把单件写出当成整套核验。
    """
    seal.local(path)
    check(not os.path.lexists(path) and part.parent == path.parent, "backup_exists")
    prior = mark(part)
    if os.name == "nt":
        part.rename(path)
    else:
        os.link(part, path, follow_symlinks=False)
        part.unlink()
    if created is not None:
        created.append(path)
    fsync_dir(path.parent)
    check(mark(path) == prior, "backup_delivery")


class Delivery:
    """分开准备，按同一批次核验。历史可查询，不自动使用无法核实的新目录。"""

    def __init__(self, owner, key, data):
        """功能名：绑定本机批次。适用条件：实际选择目标或重新打开已有记录。
        子功能：不在浏览器接受用户路径。不适用条件：不凭名称猜测归属。
        """
        self.file = folder(owner) / (safe_id(key) + ".json")
        check(data["owner"] == owner and data["id"] == key, "backup_entry")
        self.data = data
        self.paths = {k: Path(row["target"]) for k, row in data["outputs"].items()}
        check(set(self.paths) == ({"box", "key"} if data["kind"] == "portable" else {"box"}), "backup_entry")
        self.parts = {k: path.with_name(f".lingshu-{key}-{k}.part") for k, path in self.paths.items()}

    @classmethod
    def begin(cls, owner, key, at, path, recovery, stage):
        """功能名：在写第一件前记录两个目的地。适用条件：持有人已选同一批次。
        子功能：绑定目录和时间，记录内部暂存名称供清理复查。不适用条件：不保存口令、文件正文或会话。
        """
        outputs = {}
        for name, target in (("box", path), ("key", recovery)):
            if target is not None:
                seal.local(target)
                outputs[name] = dict(target=str(target), parent=scratch.identity(target.parent))
        row = cls(owner, key, dict(id=key, owner=owner, at=at, kind="portable" if recovery else "account",
                                  stage=stage.name, outputs=outputs, phase="preparing"))
        directories(row.file.parent, create=True)
        check(not os.path.lexists(row.file) and not any(os.path.lexists(p) for p in row.parts.values()), "backup_exists")
        row.save()
        return row

    @classmethod
    def read(cls, owner, key):
        """功能名：读一批历史。适用条件：持有人当前库的已有记录。
        子功能：校验记录尺寸、编号、归属和完整性。不适用条件：回执丢失或未知时不重建外部地址。
        """
        file = folder(owner) / (safe_id(key) + ".json")
        check_local_file(file)
        check(file.stat().st_size <= 65536, "backup_entry")
        return cls(owner, key, transition._read(file))

    def save(self, **fields):
        """功能名：保存本机进度。适用条件：本地单一交付任务。
        子功能：按批次原子更新。不适用条件：不改变已交付文件。
        """
        self.data.update(fields)
        transition._write(self.file, self.data)

    def prepared(self, name):
        """功能名：标记已核对的单件。适用条件：本次独占写出。
        子功能：完整记录实物。不适用条件：不表示已保存到最终位置。
        """
        output = self.data["outputs"][name]
        check(scratch.identity(self.parts[name].parent) == output["parent"], "backup_location")
        output["signature"] = mark(self.parts[name])
        self.save()

    def locate(self, name, *, full):
        """功能名：判断单个文件能否继续。适用条件：同一用户明确选过的本机目录。
        子功能：缺盘、换件、未完成和完成分开，页面只看实体和时间。不适用条件：元信息不替代读回。
        """
        target, part = self.paths[name], self.parts[name]
        output = self.data["outputs"][name]
        if not target.is_absolute() or target.anchor.startswith(("//", "\\\\")) or ".." in target.parts:
            return "unknown"
        try:
            directories(target.parent)
            if scratch.identity(target.parent) != output["parent"]:
                return "offline"
            seal.local(target)
            found = [p for p in (target, part) if os.path.lexists(p)]
            if not found:
                return "changed" if output.get("published") else "missing"
            if len(found) != 1 or not output.get("signature"):
                return "unknown"
            path, = found
            check_local_file(path)
            stat = path.lstat()
            current = [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns]
            if current != output["signature"][:4] or full and mark(path) != output["signature"]:
                return "changed"
            return "final" if path == target else "part"
        except (FileNotFoundError, PermissionError, OSError):
            return "offline"
        except (RuntimeError, ValueError, TypeError):
            return "unknown"

    def status(self):
        """功能名：区分各类交付状态。适用条件：当前人格的备份页。
        子功能：位置变化不会抹掉历史核验时间。不适用条件：不把离线当损坏。
        """
        states = {name: self.locate(name, full=False) for name in self.paths}
        if "offline" in states.values():
            state = "offline"
        elif "changed" in states.values():
            state = "changed"
        elif "unknown" in states.values():
            state = "unknown"
        elif "missing" in states.values():
            state = "incomplete"
        elif "part" in states.values():
            state = "resume"
        elif self.data.get("trial"):
            state = "tested"
        elif self.data.get("verified"):
            state = "ready"
        else:
            state = "verify"
        residue = self.data["stage"]
        check(scratch.NAME.fullmatch(residue), "backup_entry")
        pending = os.path.lexists(scratch.scratch(create=False) / residue)
        return dict(id=self.data["id"], at=self.data["at"], kind=self.data["kind"], state=state,
                    text=PHRASES[state], checked=self.data.get("verified"), trial=self.data.get("trial"),
                    remaining=pending, parts=states,
                    removable=states.get("key") == "part" and "signature" not in self.data["outputs"]["box"]
                    and states.get("box") == "missing" and self.data["phase"] == "preparing")

    def discard_key(self):
        """功能名：清理人选中的未交付恢复临时件。适用条件：备份文件还没准备好，原批次没有形成可用配对。
        子功能：只认同一未发布的临时实体。不适用条件：不删除正式文件、已成对文件或去向不明的配套件。
        """
        check(self.status()["removable"] and self.locate("key", full=True) == "part", "backup_location")
        path = self.parts["key"]
        check(not os.path.lexists(self.paths["key"]) and self.locate("box", full=True) == "missing", "backup_location")
        path.unlink()
        self.save(phase="cancelled")

    def verify_pair(self, area, *, final=False):
        """功能名：核实实际配对、账户及快照。适用条件：准备交付、继续交付或用户请求复核。
        子功能：调用现有解封组件读完整文件，核对归属、时间和清单。不适用条件：核验不启用库。
        """
        from . import backup_package as package

        chosen = {}
        for name in self.paths:
            state = self.locate(name, full=True)
            check(state == "final" or not final and state == "part", "backup_delivery")
            chosen[name] = self.paths[name] if state == "final" else self.parts[name]
        if "key" in chosen:
            seal.separate(chosen["box"], chosen["key"])
        with TemporaryFile(dir=area) as plain:
            seal.unseal(chosen["box"], plain, chosen.get("key"))
            manifest = package.unpack(plain, self.data["kind"])
            check(manifest["overview"]["owner"] == self.data["owner"] and manifest["at"] == self.data["at"],
                  "backup_delivery")
        for name, path in chosen.items():
            check(mark(path) == self.data["outputs"][name]["signature"], "backup_delivery")
        return manifest

    def commit(self, stage, created=None, *, access=None):
        """功能名：完成交付或续接中断的批次。适用条件：两处完整实物和同一份记录。
        子功能：先核对实物。已发布的那件不重复写，全部写出后从目标重新解封核对。不适用条件：不重造缺失的密钥。
        """
        from . import backup_package as package
        from .backup_jobs import checkpoint

        from . import backup_access
        if access:
            backup_access.require(*access)
        else:
            backup_access.known(self.data["owner"])
        self.verify_pair(stage.path)
        if access:
            backup_access.require(*access)
        checkpoint("deliver")
        self.save(phase="delivering")
        for name in ("key", "box"):
            if name not in self.paths:
                continue
            state = self.locate(name, full=True)
            check(state in ("part", "final"), "backup_delivery")
            if state == "part":
                writer = publish if name == "key" else package.deliver
                writer(self.parts[name], self.paths[name], created)
            check(self.locate(name, full=True) == "final", "backup_delivery")
            self.data["outputs"][name]["published"] = True
            self.save()
        manifest = self.verify_pair(stage.path, final=True)
        self.save(phase="verified", verified=moment())
        return dict(kind=self.data["kind"], id=self.data["id"], count=len(manifest["files"]),
                    at=manifest["at"], checked=True, overview=manifest["overview"])


def history(owner):
    """功能名：列出可见批次。适用条件：当前人格本机工作台。
    子功能：损坏记录单列，不自动执行任何交付。不适用条件：不列另一人格的目录。
    """
    directory = folder(owner)
    rows = []
    if directory.is_dir():
        for file in directory.glob("*.json"):
            try:
                row = Delivery.read(owner, file.stem)
                rows.append(row.status())
            except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
                rows.append(dict(state="unknown", text=PHRASES["unknown"], at=""))
    return sorted(rows, key=lambda item: str(item.get("at", "")), reverse=True)


def tried(owner, source, when):
    """功能名：记录隔离核验。适用条件：原件已经在独立位置解开、核对结构及历史。
    子功能：以内容摘要和快照时间匹配，改名仍可认出。不适用条件：不采信陌生来源或把试恢复当已启用。
    """
    try:
        for row in history(owner):
            if row["at"] != when:
                continue
            batch = Delivery.read(owner, row["id"])
            output = batch.data["outputs"]["box"]
            if output.get("signature", [None])[-1] == source[-1].hex():
                batch.save(trial=moment())
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
        pass


def reconcile(store, key, *, discard=False):
    """功能名：重新核验并继续本机交付。适用条件：持有人选定当前人格下的一条历史批次。
    子功能：只接受批次标识。保留其他备份和外部文件。不适用条件：不靠文件名猜测配对或自动更换目标。
    """
    from . import backup_access
    expected = backup_access.require(store)
    with scratch.Staging("review") as stage:
        item = Delivery.read(store.scope.owner, key)
        if discard:
            item.discard_key()
        else:
            item.commit(stage, access=(store, expected))
    return item.status()
