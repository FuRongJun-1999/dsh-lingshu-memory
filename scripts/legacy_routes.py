"""M1 的两份固定源码和迁移分流。没有运行时注册、转发或旧库访问。"""

SOURCES = {
    "0.11.4": "bc324df921cba3ebb72cc0852e3742dc633c81f2",
    "0.12.0": "ce0882ce1963717220749c5a26a3d626bc9e79b3",
}
# 早期已登记的 Windows 签出，保留 CRLF 的逐文件摘要。
BASE = {
    "md_cg/mdcg.py": "cdbe9a6bf4cc9ea8b112ccd62eb7dcd149d09c56f3d1dd470f37e66647d30ab6",
    "md_cg/security.py": "0d2f76ca79806d251a3e4212a6f4c75124bc386aa38c58f13b2e00fbdfdf0f1f",
    "package.json": "6a4c84d80a93a587cb9e48b5cefe63c5d044db825d0bf9e5a11a92241b0143b4",
    "md_cg/op_table.py": "45a168f308bed0b5de49a7ef83e5494afc029e1667d4edd99a4331ac480a7ee7",
    "md_cg/mcp_server.py": "f4149bab70a50fe2d138f43c59502321a3ade1900365aa953602a19529528393",
    "md_cg/mdcos.py": "e078845da1d6760920af690c4b429c927b3ff107aefaf509b13fd9a7725088a1",
    "md_cg/nodefile.py": "0240856a5a6362b94ad4a9c125ef36962f1bee3a1c166d0a8451d59370fbc9c8",
    "md_cg/protocol.py": "ac98f128478410082d021f92534988ab4e6ee2dc37ebf6f7a37ba5bbd9c24dc6",
    "md_cg/whitebox.py": "cd5838a27b67199a5861779f84f3551edf84cd8b46684f1f45107e8dc71e39c9",
    "md_cg/stg.py": "95c83b8d95a7e2751054d4e0c13b2712da5a6f428090734471729cdc1806fd29",
    "md_cg/sources.py": "00f18266354f3ac48872f73fe0dc6dde44e8c2db40b39a2cb0a4d7d01c874458",
    "md_cg/export.py": "36565c6b1b0e8a368e38cb4520b07753582c8e78f5565835f6a9b21dff32ecbf",
    "md_cg/test_action_derive.py": "a8c8ac709176052e05ecdbea3eb2c1b81fee025f7d1003fdae5f90946cd7d6b0",
    "md_cg/test_p2_mcp.py": "19aef4aa74aadc7fd1dbb2c5b307354128f6fbfe2d591405a1a5e3e7b122aa2f",
    "md_cg/test_protocol.py": "2e6d34ca5d3de4f89ed3462853f3b04e7ce90d0c1965a2a47f3ec62e4686034c",
    "md_cg/test_tool_face.py": "fca4f82f0c269fbe155f29a6db9c3007a989af6b74f8c15ed849da351cadd05c",
    "md_cg/test_issue434_stg_mcp_cycle_guard.py": "07b8faaf3a3116a497a749dbf0edc7ccddc89aabfc7209b658e8e0b63484dc25",
}
PINS = {
    "0.11.4": BASE,
    "0.12.0": {
        **BASE,
        "md_cg/security.py": "703c5ea77e387727bba9849e78244bb09f836b3e5ca7019140ef23f39a240f38",
        "package.json": "30ef424b19a8613d31c8bee2de3cb2ba62080ab2ee15d249830556b060507271",
        "md_cg/mcp_server.py": "47df5f370e2b3cf9b06c50ff02f02d608ef14a079ff0a8a0245826f86b55f0ba",
        "md_cg/mdcos.py": "bbad1b8a7490bde4807c9734a7e8d0e5ec617f44cec6401c32a9b4d1678c9eff",
    },
}

# 同一提交的原始 Git 对象（LF）。不能与上面的清单逐文件混用。
GIT_BASE = {
    "md_cg/mdcg.py": "73d96b82b6593dbc358bfa6deb43cc044432acd572c5fefd230d33b046cd7914",
    "md_cg/security.py": "c7922f7dbe659e1bf5db266936492a64c25f6aed8807169a6744b83abda8d7d3",
    "package.json": "42fdd3ffc63ac24eec80e77d0dac588b13a039ecdf61e87284833370cdc13aa6",
    "md_cg/op_table.py": "ae2969c6c7bf055112f0006fca524b781db198455f2d491e996216549bbf1ca1",
    "md_cg/mcp_server.py": "8aad94e402c8af66e6ddcaa194577189839b36cbdd975ceac02b644ac75b2035",
    "md_cg/mdcos.py": "a8b4835794d048fa7a0195d8e3a8900d16dad85bb5edc3e24e38e7a2ad9d7163",
    "md_cg/nodefile.py": "2198b8ba1cf222ff00ad5ae35fe9e74931154fbc14eee26dc5f9a952793d1534",
    "md_cg/protocol.py": "d38909db2efacacfb16c15a50926f06d2556a99a48a1c8272fb0eb7e1a918059",
    "md_cg/whitebox.py": "aba3123f91d2092a78c7b119ad96842dd5a5b8403346276bbf668beebff4b4ff",
    "md_cg/stg.py": "42ad24f6cbd95244be7406a45c6500e06e44983d89012d7a03a9e55d45c275b9",
    "md_cg/sources.py": "661324acf29211251107f2e90da3cf3083ce11dcd5985c479531043e498cbd72",
    "md_cg/export.py": "e20bd8e6c11bda6630c6eeef0a136662f758a082a37e618f49cd48ae1a35110d",
    "md_cg/test_action_derive.py": "d0b01f572c704c6e77ab979bcfef41a1c9f4df6b2f8d7d9594175170712df0ef",
    "md_cg/test_p2_mcp.py": "00dbf756227e7fbad3490a5a1d8a8707322c81cdf9783ae43154b772d0ea08c3",
    "md_cg/test_protocol.py": "dbae8ad4133f9357941bc3d2a32cde38041d07d229c54c8a8d5ac3812f60e7e8",
    "md_cg/test_tool_face.py": "666b6c0b5be3b1627cb677829276724ae70726e075c699bc82eda5befd0b4809",
    "md_cg/test_issue434_stg_mcp_cycle_guard.py": "450080f8c793c01099e8aaf721f1d413de9f85978a5c1b3f052dac731873ac01",
}
GIT_PINS = {
    "0.11.4": GIT_BASE,
    "0.12.0": {
        **GIT_BASE,
        "md_cg/security.py": "6e4470699cc6d2b1b66b7034309ee04aaf6b8a88755c628e2141cab56b55190b",
        "package.json": "8942eb1ee2873986b916759e930b4bc8bb6024940c2ea580f74975be7457b8ab",
        "md_cg/mcp_server.py": "0809dc17ae4f16b7ad612b16f7bfea60bac747df84501f9167ba531f878bd0bf",
        "md_cg/mdcos.py": "eeaca78eeceb5f5672caed2249b6a4d85413aca84debb4165e89307619faff7c",
    },
}

# 迁移方向和副作用上界。旧工具本身一律不在新宿主注册。
# 保守登记可能写入的动作，不能用这张表给任何旧请求授权。
GROUPS = (
    ("read route recent", "memory_read / memory_get", "检索、调阅或更新近期记忆"),
    ("write profiles state_event", "Engine.submit", "可能新增、归并或修订"),
    ("state_view", "memory_history", "查看状态与版本"),
    ("verify review", "复核扩展", "可产生核验结论、复核记录和状态变动"),
    ("forget protect", "治理扩展", "可变更保护、遗忘或恢复状态"),
    (
        "identity consistency self_state metacognition evolution",
        "身份与自我扩展",
        "可读取敏感画像或改变自我状态",
    ),
    ("sustain scrub maintain consolidate", "维护扩展", "可批改文件、索引、服务状态"),
    ("predict causal insight theory", "推演扩展", "可读取关系或登记推演、反馈"),
    ("goal task", "工作树扩展", "可读取或变更目标、任务、会话关联"),
    ("info help status audit", "诊断扩展", "状态、审计或工具说明披露"),
    ("index_code index_doc", "编目扩展", "扫描外部路径并可能写索引"),
    ("ref", "引用扩展", "可读外部内容或清理引用"),
    ("whitebox", "知识扩展", "可查询或写入独立知识库"),
    ("link edges", "图扩展", "可披露或修改关系、发布、导入、撤回"),
    ("session", "会话扩展", "可调阅、压缩、改变会话可见性"),
    ("ingest export", "导入导出扩展", "可读取外部文件、写库或向外写文件"),
    ("ccg", "CCG 扩展", "可编译、复核、签章或修改关联"),
)
DESTINATIONS = {
    op: (where, risk) for names, where, risk in GROUPS for op in names.split()
}
# 仅供理解旧意图，同一分组下的入口不共享参数、权限或默认值。
ALIASES = {
    "remember": "write",
    "recall": "read",
    "search": "read",
    "get": "read",
    "reflect": "write",
    "verify": "verify",
    "flywheel": "maintain",
    "mine_fix_pairs": "maintain",
    "rejected": "review",
    "unresolved": "review",
    "propose": "review",
    "review_list": "review",
    "review_decide": "review",
    "review_records": "review",
    "forget": "forget",
    "protect": "protect",
    "forgetting_history": "protect",
    "restore": "forget",
    "identity": "identity",
    "consistency": "consistency",
    "metacognition": "metacognition",
    "self_state": "self_state",
    "predict": "predict",
    "causal": "causal",
    "evolution": "evolution",
    "health": "status",
    "whoami": "identity",
    "ingest": "ingest",
    "watermarks": "ingest",
    "whitebox": "whitebox",
    "service_info": "info",
}
DELEGATES = {
    "whitebox": ("whitebox", "dispatch"),
    "ingest": ("sources", "run"),
    "export": ("export", "run"),
    "insight": ("mdcos", "insight"),
    "maintain": ("mdcos", "maintain"),
    "consolidate": ("mdcos", "consolidate_run"),
}


def destination(tool, operation, action):
    """功能名：给旧意图分配复核去向和副作用上界。
    适用条件：已定位旧分派代码。子功能：区分别名、时空图、恢复和普通读。
    不适用条件：执行旧协议、把旧权限自动翻译成读写资格。
    """
    if tool == "stg":
        return "时空图扩展", "可披露时间、关系和观察轴"
    family = operation if tool == "cg" else ALIASES[tool.removeprefix("mdcg_")]
    target, effect = DESTINATIONS[family]
    if family == "forget" and (action == "restore" or tool == "mdcg_restore"):
        return "治理扩展 · 恢复待核", "可能恢复已遗忘内容"
    if tool == "mdcg_get":
        return "memory_get", "按旧编号读取，须重绑定新引用"
    if family == "recent" and action != "list":
        return "近期记忆扩展", "改变近期记录"
    if family == "profiles" or tool == "mdcg_reflect":
        return "画像与反思扩展", effect
    return target, effect


def parameter_plan(tool, operation, key):
    """功能名：为每个旧参数指定去向。适用条件：静态迁移清单。
    子功能：标出重绑定、人工重建和没有对应语义的参数。不适用条件：传参或执行。
    """
    if key in {
        "actor",
        "as_unit",
        "session",
        "project",
        "workspace",
        "tenant",
        "owner",
        "root",
    }:
        return "host_only"
    if key in {"op", "action"}:
        return "explicit_dispatch_review"
    if operation in {"read", "route", "mdcg_get", "mdcg_recall", "mdcg_search"}:
        return {
            "query": "memory_read.query",
            "node_id": "rebind_then_memory_get",
            "offset": "restart_then_memory_next.cursor",
            "budget_tokens": "reprice_budget",
            "max_item_tokens": "reprice_budget",
            "validity": "rebuild_both_horizons",
        }.get(key, "unsupported")
    if operation in {"write", "mdcg_remember"} and key == "content":
        return "review_then_Engine.submit"
    return "unsupported"
