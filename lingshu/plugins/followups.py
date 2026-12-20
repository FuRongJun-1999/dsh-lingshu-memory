"""知识条目与技能的只读复核清单，命令行和本机首页共用。"""

from __future__ import annotations

from dataclasses import asdict

from ..kernel import View
from . import assets, knowledge
from .learning import Skill


def collect(
    view: View, *, include_candidates: bool = False
) -> tuple[tuple[Skill, ...], dict[str, list[dict]]]:
    """功能名：按同一份持有人视图整理知识与技能待办。
    适用条件：当前可见原件与部件已确定，首页可以同时请求技能候选。
    子功能：在本次调用中复用一次试验判定，返回候选和按知识、技能分开的待办摘要。
    不适用条件：不读取上一份视图的学习结论，不确认发布，不对外执行技能。
    """
    candidates, tasks = assets.review(view, include_candidates=include_candidates)
    return candidates, {
        "entries": [asdict(item) for item in knowledge.pending(view)],
        "skills": tasks,
    }
