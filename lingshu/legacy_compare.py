"""双向复核两份静止副本。仅输出分类计数和清单摘要，不读取现役宿主配置。"""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from .adapters import frozen
from .kernel.ledger import canonical, loads
from .kernel.model import check
from .plugins.legacy_fields import category
from .plugins.legacy_sidecars import classify


@dataclass(frozen=True, repr=False)
class Copy:
    """一份受控副本及外置清单，摘要由持有人独立保管。"""

    root: Path
    manifest: Path
    digest: str

    def read(self):
        """功能名：重读全部文件。适用条件：明确指定副本和外置清单。
        子功能：按路径核对双向覆盖，逐件流式复算，保留大小和内容摘要。
        不适用条件：复用抽样结果、读取外部引用，或将目录大小当作完整性证明。
        """
        rows = {}
        for member in frozen.inventory(self.root, self.manifest, self.digest):
            frozen.checked(member)
            rows[member.name] = (member.size, member.sha256)
        return rows


def _side(rows, other, digest):
    """功能名：按本侧分类汇总差异。适用条件：两边均通过字节核对。
    子功能：单侧独有、同名变化与未变逐组互斥，按各自大小分类。
    不适用条件：输出文件名、逐件摘要，或把同内容异名认定为改名。
    """
    groups = defaultdict(Counter)
    for name, entry in rows.items():
        label, _ = classify(category(name), name, entry[0])
        state = "only_here"
        if name in other:
            state = "unchanged" if entry == other[name] else "modified"
        groups[label][state] += 1
    return dict(
        manifest_sha256=digest,
        files=len(rows),
        bytes=sum(size for size, _ in rows.values()),
        groups=dict(groups),
    )


@dataclass(frozen=True, repr=False)
class Additions:
    """仅为两份指定清单标注已知新增，不授予忽略、导入或放行资格。"""

    path: Path
    digest: str

    def read(self, roots, before, after):
        """功能名：固定已知新增名单。适用条件：持有人另行确认的外置文件与独立摘要。
        子功能：限定两份清单的方向，拒绝重复声明，名单内路径只作比较键。
        不适用条件：根据名称模式、当前库状态或口头说明跳过差异。
        """
        path = frozen.local(self.path).resolve()
        check(
            not any(path.is_relative_to(root) for root in roots)
            and not any(path.samefile(c.manifest) for c in (before, after))
            and type(self.digest) is str
            and frozen.DIGEST.fullmatch(self.digest),
            "annotations",
        )
        member = frozen.Member(path, "annotations", path.stat().st_size, self.digest)
        check(0 < member.size <= frozen.CHUNK, "annotations")
        value = loads(frozen.checked(member, frozen.CHUNK))
        check(
            type(value) is dict
            and value.keys() == {"format", "before", "after", "entries"}
            and value["format"] == "frozen-additions/1"
            and value["before"] == before.digest
            and value["after"] == after.digest
            and type(value["entries"]) is list
            and 0 < len(value["entries"]) <= 4096,
            "annotations",
        )
        entries = {}
        for row in value["entries"]:
            check(
                type(row) is dict
                and row.keys() == {"path", "size", "sha256"}
                and type(row["path"]) is str
                and row["path"] not in entries
                and type(row["size"]) is int
                and row["size"] >= 0
                and type(row["sha256"]) is str
                and frozen.DIGEST.fullmatch(row["sha256"]),
                "annotations",
            )
            entries[row["path"]] = row["size"], row["sha256"]
        return entries


def compare(before: Copy, after: Copy, *, known: Additions | None = None):
    """功能名：对照预演与复核副本。适用条件：两套独立目录，清单在两者之外。
    子功能：交错重读两遍，按原路径和字节比较，已标注的新增仍计入全部差异。
    不适用条件：断言写入已停、认证持有人、传递授权或执行切换。
    """
    roots = [frozen.local(c.root, True).resolve() for c in (before, after)]
    check(
        not roots[0].samefile(roots[1])
        and not roots[0].is_relative_to(roots[1])
        and not roots[1].is_relative_to(roots[0]),
        "copies",
    )
    for copy in (before, after):
        manifest = frozen.local(copy.manifest).resolve()
        check(not any(manifest.is_relative_to(root) for root in roots), "manifest")
    entries = known.read(roots, before, after) if known is not None else {}
    old, new = before.read(), after.read()
    check(before.read() == old and after.read() == new, "changed")
    if known is not None:
        check(known.read(roots, before, after) == entries, "changed")
        check(
            all(
                name not in old and new.get(name) == row
                for name, row in entries.items()
            ),
            "annotations",
        )

    paths = dict(unchanged=0, modified=0, removed=0, added=0)
    same_size = 0
    for name, entry in old.items():
        if name not in new:
            paths["removed"] += 1
        elif entry == new[name]:
            paths["unchanged"] += 1
        else:
            paths["modified"] += 1
            same_size += int(entry[0] == new[name][0])
    paths["added"] = len(new) - paths["unchanged"] - paths["modified"]
    status = "MATCH"
    if paths["added"] or paths["removed"] or paths["modified"]:
        status = "DATA_CHANGED"
    elif before.digest != after.digest:
        status = "MANIFEST_CHANGED"
    report = dict(
        format="frozen-compare/1",
        status=status,
        before=_side(old, new, before.digest),
        after=_side(new, old, after.digest),
        paths=paths,
        modified_same_size=same_size,
        activation="BLOCK",
        written=0,
    )
    if known is not None:
        report["annotations"] = dict(
            list_sha256=known.digest,
            known_additions=len(entries),
            other_additions=paths["added"] - len(entries),
        )
    return report


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        """功能名：收窄参数报错。适用条件：命令行解析失败。
        子功能：返回固定状态和用法退出码。不适用条件：回显原始参数或文件名。
        """
        self.exit(2, '{"status":"ARGUMENTS","written":0,"activation":"BLOCK"}\n')


def main(argv=None):
    """功能名：只读双副本核对。适用条件：持有人明确提交两套输入。
    子功能：可附一份已知新增名单，保持原有退出码和总量，不输出单件信息或局部结果。
    不适用条件：把退出码零当作生产验收。
    """
    parser = _Parser(description=__doc__, allow_abbrev=False)
    for tag in ("before", "after"):
        parser.add_argument(f"--{tag}-root", type=Path, required=True)
        parser.add_argument(f"--{tag}-manifest", type=Path, required=True)
        parser.add_argument(f"--{tag}-digest", required=True)
    parser.add_argument(
        "--known-additions",
        nargs=2,
        action="append",
        metavar=("LIST", "SHA256"),
        help="仅标注逐件核实的新增项，仍报告差异并保持阻断",
    )
    args = parser.parse_args(argv)
    known = None
    if args.known_additions:
        if len(args.known_additions) != 1:
            parser.error("annotations")
        path, digest = args.known_additions[0]
        known = Additions(Path(path), digest)
    try:
        report = compare(
            Copy(args.before_root, args.before_manifest, args.before_digest),
            Copy(args.after_root, args.after_manifest, args.after_digest),
            known=known,
        )
    except (OSError, ValueError, OverflowError, RecursionError, MemoryError):
        print('{"status":"BLOCK","written":0,"activation":"BLOCK"}')
        return 1
    print(canonical(report))
    return 0 if report["status"] == "MATCH" else 3


if __name__ == "__main__":
    raise SystemExit(main())
