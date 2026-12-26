"""同一份已获准查阅的材料有三个维度。原件指纹只核字节，版本说明来历，证据保留原裁定。"""

from base64 import b64decode, b64encode
from dataclasses import asdict, dataclass
from hashlib import sha256

from .ledger import canonical, loads
from .model import Rejected, check


@dataclass(frozen=True)
class Original:
    """正文按原字符串编码。查档单列字节流，含可能存在的 BOM。"""

    form: str
    size: int
    sha256: str

    @classmethod
    def measure(cls, form, raw):
        """功能名：量取原件。适用条件：原入口已复核字节。子功能：按字节计长、摘要。不适用条件：核准内容。"""
        return cls(form, len(raw), sha256(raw).hexdigest())


@dataclass(frozen=True)
class Version:
    """前身以来源内的版本号表示。不可见时留空，不按同名补链。"""

    source: str
    record: str
    version: str
    previous: str | None
    action: str
    known: str | None
    occurred: str | None
    precision: str | None


@dataclass(frozen=True)
class Evidence:
    """论证、审阅、用途各自取自原库，缺失值表示该源无此判据。"""

    belief: str | None
    complete: bool | None
    verification: str | None
    reviewed_version: str | None
    use: str


@dataclass(frozen=True)
class Material:
    """单版只读投影。native 保存已筛选的完整详情，不能用于恢复权限或重放写入。"""

    original: Original
    version: Version
    evidence: Evidence
    native: str
    raw: bytes | None = None

    @classmethod
    def personal(cls, item, row):
        """功能名：接入个人版次。适用条件：详情及行来自同一可见视图。
        子功能：时间保留原始偏移，证据路径、反证和引语只取已过滤详情。
        不适用条件：从未过滤的 Note 回填引用或签发受管核准。
        """
        note = row.note
        check(
            item["id"] == item["version"] == note.id
            and item["revision"] == row.revision,
            "integrity",
        )
        prior = item["prior"]
        action = "record"
        if item["override_of"]:
            action = "override"
        elif prior:
            action = "correct" if row.corrected else "change"
        return cls(
            Original.measure("text", item["content"].encode("utf8")),
            Version(
                "personal",
                note.id,
                note.id,
                prior,
                action,
                row.known.isoformat(),
                note.occurred.isoformat(),
                "datetime",
            ),
            Evidence(item["belief"], item["complete"], None, None, item["use"]),
            canonical(item),
        )

    @classmethod
    def managed(cls, item, previous):
        """功能名：接入受管版次。适用条件：当前和所选版本均已核读。
        子功能：保留前版、所核版本和本次用途。不适用条件：将历史核准沿用到新版。
        """
        review = item["review"]
        reviewed = review["reviewed_version"] if review is not None else None
        check((item["verification"] == "verified") == (review is not None), "integrity")
        if review is not None:
            check(
                item["action"] == "verify" and previous and reviewed == previous,
                "integrity",
            )
        if not item["current"] or review is None:
            check(item["use"] == "reference_only", "integrity")
        day = item.get("occurred_on")
        return cls(
            Original.measure("text", item["content"].encode("utf8")),
            Version(
                "managed",
                item["id"],
                item["version"],
                previous,
                item["action"],
                item["known_at"],
                day,
                "day" if day else None,
            ),
            Evidence(None, None, item["verification"], reviewed, item["use"]),
            canonical(item),
        )

    @classmethod
    def legacy(cls, source):
        """功能名：接入旧件查档。适用条件：原库已批准查当前绑定的原始文件。
        子功能：逐字节保留，严格解码供页面查阅，非法编码按完整性错误拒绝。不适用条件：将旧文件当成当前修订正文。
        """
        item = dict(source)
        raw = item.pop("raw")
        check(
            item["verification"] == "unverified" and item["use"] == "reference_only",
            "integrity",
        )
        check(type(raw) is bytes, "integrity")
        try:
            item["content"] = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise Rejected("integrity") from None
        return cls(
            Original.measure("legacy_file", raw),
            Version(
                "managed",
                item["id"],
                item["version"],
                None,
                "original",
                None,
                None,
                None,
            ),
            Evidence(None, None, item["verification"], None, item["use"]),
            canonical(item),
            raw,
        )

    def describe(self):
        """功能名：生成统一说明。适用条件：本次查阅。子功能：区分三种语义。不适用条件：作为跨库身份。"""
        return dict(
            format="material-v1",
            original=asdict(self.original),
            version=asdict(self.version),
            evidence=asdict(self.evidence),
        )

    def detail(self):
        """功能名：兼容已有详情。适用条件：只读工作台。子功能：并列返回原生详情。不适用条件：对外传输备份。"""
        return dict(item=loads(self.native), material=self.describe())

    def pack(self, dataset):
        """功能名：编码隔离对账件。适用条件：可信调用方固定源库清单号，同一清单内唯一。
        子功能：原生字段和当前投影一起保存，不舍弃未知字段和原文件字节。
        不适用条件：整库备份、页面下载、保存会话凭据或自动签发目标权限。
        """
        check(type(dataset) is str and bool(dataset.strip()), "identifier")
        return canonical(
            dict(
                dataset=dataset,
                **self.detail(),
                file=b64encode(self.raw).decode("ascii")
                if self.raw is not None
                else None,
            )
        ).encode("utf8")

    def verify_copy(self, dataset, packet):
        """功能名：复核副本。适用条件：本次重新获准取得的同版材料与固定源库。
        子功能：逐字节比较再交还原生详情和原字节，授权、核验或内容变化即中止。
        不适用条件：脱离原库判断可见性或将对账成功视为事实验证。
        """
        check(type(packet) is bytes and packet == self.pack(dataset), "integrity")
        payload = loads(packet.decode("utf8"))
        file = payload["file"]
        raw = b64decode(file, validate=True) if file is not None else None
        return payload["item"], raw

    @property
    def coordinate(self):
        """功能名：定位单版。适用条件：同一源库清单。
        子功能：区分同号异源、同号异版及同版旧件。不适用条件：跨清单按名称去重。
        """
        v = self.version
        return v.source, v.record, v.version, self.original.form


def reconcile(dataset, live, copies):
    """功能名：整批只读对账。适用条件：原入口重新授权核读的清单和隔离副本的键值对。
    子功能：逐版核对，缺件、多件、重号和任一字节变化全部阻断，不返回部分成功内容。
    不适用条件：推断未列项目已迁入、授予新库权限或绕过交付前的复核。
    """
    check(type(dataset) is str and bool(dataset.strip()), "identifier")
    remaining = {}
    for key, packet in copies:
        check(key not in remaining, "duplicate_version")
        remaining[key] = packet
    count = 0
    for material in live:
        key = material.coordinate
        check(key in remaining, "missing_version")
        material.verify_copy(dataset, remaining.pop(key))
        count += 1
    check(not remaining, "unexpected_version")
    return count
