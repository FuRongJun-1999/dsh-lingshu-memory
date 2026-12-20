"""可携带的清单数据与接收方的布尔用例回放。只读取数据，不执行步骤，不继承发送方权限。"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from ..kernel.ledger import canonical, digest, loads, sequence
from ..kernel.model import check, key, text

FORMAT = "lingshu/checklist-1"


@dataclass(frozen=True)
class Recipe:
    name: str
    version: str
    fields: tuple[str, ...]
    required: tuple[str, ...]
    steps: tuple[str, ...]
    boundary: str

    def __post_init__(self):
        """功能名：检查一份可携带的技能清单。
        适用条件：给出名称、版本、输入字段、必需条件、文字步骤和使用边界。
        子功能：按类型和数量限制核对各组内容，禁止组内重复，必需项必须在声明字段内。
        不适用条件：不把文字步骤解析成程序，不检查该技能在本机是否可用。
        """
        check(
            text(self.name, 80) and key(self.version) and text(self.boundary, 480),
            "recipe",
        )
        for items, n, size in (
            (self.fields, 8, 48),
            (self.required, 8, 48),
            (self.steps, 12, 240),
        ):
            check(
                type(items) is tuple
                and 1 <= len(items) <= n
                and all(text(x, size) for x in items)
                and len(set(items)) == len(items),
                "recipe",
            )
        check(set(self.required) <= set(self.fields), "schema")

    @property
    def id(self):
        # 撤回后，账本仍保留已用过的版本编号。
        """功能名：生成技能名称与版本对应的登记编号。
        适用条件：清单已经通过结构检查。
        子功能：根据名称和版本计算稳定编号，供同版重复登记检查。
        不适用条件：不是内容相等或作者身份的凭证，撤回后也不能复用旧编号。
        """
        return "asset-" + digest([self.name, self.version])[:32]

    def pack(self):
        """功能名：生成可携带的清单文本。
        适用条件：已有结构完整的清单对象。
        子功能：按固定格式编码清单数据，加入格式代号和内容摘要。
        不适用条件：不附带训练原文、发布决定或执行权限。
        """
        fields = asdict(self)
        return canonical(
            {"format": FORMAT, "recipe": fields, "checksum": digest([FORMAT, fields])}
        )


def unpack(blob):
    """功能名：将外部清单严格还原为数据。
    适用条件：输入是长度受限的清单文本。
    子功能：核对格式、精确字段集、数组、各项内容和摘要，再返回清单。
    不适用条件：不执行文本，不接受来源方自报的验证结果，摘要不能认证作者。
    """
    check(text(blob, 16000), "recipe")
    data = loads(blob)
    check(
        type(data) is dict
        and set(data) == {"format", "recipe", "checksum"}
        and data["format"] == FORMAT,
        "format",
    )
    info = data["recipe"]
    check(
        type(info) is dict
        and set(info) == {"name", "version", "fields", "required", "steps", "boundary"},
        "recipe",
    )
    # 先核对字段类型和文本，再按规范编码复核摘要。
    recipe = Recipe(
        info["name"],
        info["version"],
        sequence(info["fields"]),
        sequence(info["required"]),
        sequence(info["steps"]),
        info["boundary"],
    )
    check(data["checksum"] == digest([FORMAT, info]), "checksum")
    return recipe


@dataclass(frozen=True)
class Replay:
    status: str
    passed: int
    failures: tuple[str, ...]
    missing: tuple[str, ...]


def replay(recipe, cases):
    """功能名：独立核对清单是否符合接收方的标注用例。
    适用条件：每个用例由独立来源编号、完整布尔输入和预期结果组成。
    子功能：比对每次预测，记录反例，检查全条件成功例与逐个缺少必需项的失败例。
    不适用条件：不根据这些用例改写清单，不用重放通过替代本机确认。
    """
    check(type(recipe) is Recipe and type(cases) is tuple, "cases")
    seen = set()
    failed = []
    eliminated = set()
    positive = False
    for row in cases:
        check(type(row) is tuple and len(row) == 3, "cases")
        source, values, outcome = row
        check(key(source) and source not in seen, "same_source")
        seen.add(source)
        check(
            type(outcome) is bool
            and type(values) is dict
            and set(values) == set(recipe.fields)
            and all(type(v) is bool for v in values.values()),
            "schema",
        )
        off = [c for c in recipe.required if not values[c]]
        if outcome != (not off):
            failed.append(source)
        elif not off:
            positive = True
        elif len(off) == 1:
            eliminated.add(off[0])
    gaps = [c for c in recipe.required if c not in eliminated]
    if not positive:
        gaps.append("全部条件具备的成功例")
    status = "counterexample" if failed else "need_cases" if gaps else "covered"
    return Replay(status, len(cases) - len(failed), tuple(failed), tuple(gaps))
