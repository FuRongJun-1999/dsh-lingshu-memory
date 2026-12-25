"""本机证据包。来源由宿主当前可读原件生成，外来的回执不能授予权限。"""

from dataclasses import dataclass
from hashlib import sha256
from typing import Callable

from framework.evidence_delivery import deliver, inventory
from framework.scalars import identifier, integer

from ..kernel.model import check, text


@dataclass(frozen=True)
class Quota:
    """整包和两个通道各自的 UTF-8 上限，另受宿主的最终展示预算约束。"""

    total_bytes: int = 32768
    raw_bytes: int = 30720
    derived_bytes: int = 6144

    def __post_init__(self):
        """功能名：检查交付限额。
        适用条件：宿主指定上限。
        子功能：允许单路为零，整包至多二百五十六千字节。
        不适用条件：布尔值或越界一律拒绝。
        """
        check(
            all(
                integer(n) and n <= 262144
                for n in (self.total_bytes, self.raw_bytes, self.derived_bytes)
            ),
            "budget",
        )


@dataclass(frozen=True)
class Delivery:
    """一份完整交付和单独保留的回执。只交付 packet 时按 packet 计费。"""

    packet: dict
    receipt: dict


def _item(
    ident: str,
    revision: int,
    source: str,
    body: str,
    anchor: str,
    *,
    role: str,
    speech: str,
    position: str = "uncertain",
    parents: tuple = (),
) -> dict:
    """功能名：为原件或派生材料登记本次可复查的出处。
    适用条件：调用侧已取得范围内的完整正文，并按真实版本核实所有直接父项。
    子功能：严格分开记录作者和形成方式，逐份绑定父版本及原文字节摘要。
    不适用条件：未知角色、空摘要、多层转述、重复父件和旧标签不能直接交付。
    """
    check(
        all(identifier(v) and text(v) for v in (ident, source, anchor))
        and integer(revision)
        and revision > 0
        and text(body, 65536),
        "source",
    )
    check(
        role in ("user", "assistant", "tool", "document")
        and position in ("affirm", "deny", "uncertain"),
        "source",
    )
    check(
        speech
        in (
            ("summary", "profile", "status")
            if parents
            else ("statement", "plan", "promise", "guess", "superseded")
        ),
        "source",
    )
    check(
        len(parents) <= 8
        and all(p["provenance"]["source_kind"] == "raw" for p in parents),
        "lineage",
    )
    pins = [dict(p["provenance"]["locator"]) for p in parents]
    check(len({ident, *(p["node_id"] for p in pins)}) == 1 + len(pins), "lineage")
    return {
        "provenance": {
            "locator": {
                "node_id": ident,
                "revision": revision,
                "content_sha": sha256(body.encode()).hexdigest(),
            },
            "source_id": source,
            "source_kind": "derived" if parents else "raw",
            "derived_from": pins,
            "role": role,
            "speech": speech,
            "anchor": anchor,
            "position": position,
        },
        "body": body,
        "content_type": "untrusted_markdown",
    }


def _pack(
    anchor: str,
    raw: list[dict],
    derived: list[dict],
    quota: Quota,
    *,
    gaps: tuple[str, ...] = (),
    disputed: bool = False,
    fits: Callable[[dict], bool] | None = None,
) -> Delivery:
    """功能名：交付实际可用的两组材料和不含正文的回执。
    适用条件：一个限定事项的查询，输入已分通道核对排序，所有原件来自同一授权视图。
    子功能：共用参考契约的整条预算和缺口重算，已知不能展示的争议整组暂缓。
    不适用条件：不接受用户提供的预制证据行，不把可读、相似或完整等同于事实成立。
    """
    check(type(quota) is Quota and text(anchor), "evidence")
    packet = deliver(
        (anchor,),
        raw,
        derived,
        total_bytes=quota.total_bytes,
        raw_bytes=quota.raw_bytes,
        derived_bytes=quota.derived_bytes,
        gaps=gaps,
        withheld=(anchor,) if disputed else (),
        fits=fits,
    )
    return Delivery(packet, inventory(packet))
