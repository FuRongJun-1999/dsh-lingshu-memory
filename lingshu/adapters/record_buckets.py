"""受管账本的可重建分桶。普通索引随版本一起提交，任何命中仍须复核原件。"""

from ..kernel.records import known_day

_ADDRESS = ("route_scope", "route_part", "route_known", "route_event", "route_purpose")
COLUMNS = (*_ADDRESS, "route_witness")
_FIELDS = ",".join(COLUMNS)
# 长度前缀保留列边界。写入时另存投影，局部索引只登记缺失或不一致的位置。
_WITNESS = "||".join(f"length({k})||':'||{k}" for k in _ADDRESS)
_MISSING = " OR ".join(field + " IS NULL" for field in COLUMNS)
_MISSING += " OR route_witness IS NOT (" + _WITNESS + ")"
_INDEXES = {
    "route_identity": "(route_scope,seq DESC)",
    "route_by_known": "(route_scope,route_known,seq DESC)",
    "route_by_event": "(route_scope,route_event,seq DESC) WHERE route_event<>''",
    "route_by_purpose": "(route_scope,route_purpose,seq DESC) WHERE route_purpose<>''",
    "route_incomplete": "(seq) WHERE " + _MISSING,
}
_SCHEMA = {
    name: "CREATE INDEX " + name + " ON revisions" + definition
    for name, definition in _INDEXES.items()
}
_SCHEMA["route_changed"] = (
    "CREATE TRIGGER route_changed AFTER UPDATE OF "
    + _FIELDS
    + ",seq,id,entry,version ON revisions "
    "WHEN OLD.route_scope IS NOT NULL AND NEW.route_scope IS NOT NULL BEGIN "
    "UPDATE revisions SET route_scope=NULL WHERE seq=NEW.seq; END"
)


def _schema(db):
    """功能名：读取路由定义。适用条件：读事务或显式重建。
    子功能：核对本表索引与触发器原定义。不适用条件：信任同名替代物或重建其他表。
    """
    return dict(
        db.execute(
            "SELECT name,sql FROM sqlite_master WHERE tbl_name='revisions' "
            "AND type IN ('trigger','index')"
        )
    )


def values(identity, event):
    """功能名：生成一版的检索位置。
    适用条件：来自当前提交或已验证的历史版本。
    子功能：保留真实范围、部件、UTC 记录日、明确发生日与用途，用空串表示未声明。
    不适用条件：将空值当通配授权或把用途当事实。
    """
    address = (
        identity["scope"],
        identity["part"],
        known_day(event),
        event.get("occurred_on", ""),
        event.get("purpose", ""),
    )
    return (*address, "".join(f"{len(v)}:{v}" for v in address))


def present(db):
    """功能名：识别已安装的分桶列。
    适用条件：兼容现有个人受管库和早期未建索引的版本。
    子功能：检查各列，不改变旧库结构。
    不适用条件：把列存在视为内容完整。
    """
    fields = {row[1] for row in db.execute("PRAGMA table_info(revisions)")}
    return fields.issuperset(COLUMNS)


def ready(db):
    """功能名：决定能否使用分桶定位。
    适用条件：账户已绑定且位于同一读取事务。
    子功能：缺索引、旧版客户端追写、分桶被修改时退回获准版本的逐项筛选。
    不适用条件：替代维护者的完整审计或依靠缓存扩大读权。
    """
    actual = _schema(db)
    if any(actual.get(k) != sql for k, sql in _SCHEMA.items()):
        return False
    return (
        db.execute(
            "SELECT 1 FROM revisions INDEXED BY route_incomplete WHERE "
            + _MISSING
            + " LIMIT 1"
        ).fetchone()
        is None
    )


def install(db):
    """功能名：建立可重建的身份、日期和用途索引。
    适用条件：新账户初始化或维护者在独占事务内明确要求重建。
    子功能：允许旧客户端省略投影，修改投影或版本后使其失效，空缺通过局部索引检出。
    不适用条件：普通搜索自动变更旧库，或借索引恢复已撤回记录。
    """
    fields = {row[1] for row in db.execute("PRAGMA table_info(revisions)")}
    for field in COLUMNS:
        if field not in fields:
            db.execute("ALTER TABLE revisions ADD COLUMN " + field + " TEXT")
    actual = _schema(db)
    for name, sql in _SCHEMA.items():
        if actual.get(name) == sql:
            continue
        if name in actual:
            kind = "INDEX" if name in _INDEXES else "TRIGGER"
            db.execute(f"DROP {kind} {name}")
        db.execute(sql)


def update(db, seq, address):
    """功能名：登记已核版本的查询位置。
    适用条件：初次填入空位，或维护者已使旧投影失效。
    子功能：按版本序号更新分桶，不修改原件、版本摘要或历史回执。
    不适用条件：用户提交任意位置或读取时就地修补。
    """
    db.execute(
        "UPDATE revisions SET route_scope=NULL WHERE seq=? AND route_scope IS NOT NULL",
        (seq,),
    )
    db.execute(
        "UPDATE revisions SET (" + _FIELDS + ")=(?,?,?,?,?,?) WHERE seq=?",
        (*address, seq),
    )


def recent_floor(db, scopes, ceiling, count):
    """功能名：定位授权范围内的近期修订。
    适用条件：已核实索引齐备且读者范围数量有限。
    子功能：按各范围倒序取第 count+1 个序号，最大值划分近期与旧段。各段可直接归并。
    不适用条件：在热段截止处停止检索，或把不属于读者的写入计入近期窗口。
    """
    floor = 0
    for scope in scopes:
        row = db.execute(
            "SELECT seq FROM revisions INDEXED BY route_identity "
            "WHERE route_scope=? AND seq<=? ORDER BY seq DESC LIMIT 1 OFFSET ?",
            (scope, ceiling, count),
        ).fetchone()
        if row:
            floor = max(floor, row[0])
    return floor


def _dates(filters):
    """功能名：形成日期条件。适用条件：起止日已校验。
    子功能：区分发生日与记录日，包含首尾，收窄时排除无发生日的记录。
    不适用条件：按时区猜测发生日。
    """
    conditions, args = [], []
    day = "e.route_event" if filters.date_by == "occurred" else "e.route_known"
    if (filters.since or filters.through) and filters.date_by == "occurred":
        conditions.append("e.route_event<>''")
    if filters.since and filters.since == filters.through:
        conditions.append(day + "=?")
        args.append(filters.since)
    else:
        if filters.since:
            conditions.append(day + ">=?")
            args.append(filters.since)
        if filters.through:
            conditions.append(day + "<=?")
            args.append(filters.through)
    return conditions, args


def small_calendar(db, scopes, filters):
    """功能名：识别适合从日期查起的范围。
    适用条件：分桶就绪，当前查询指定日期。
    子功能：只在日期索引中试探至多 1025 个位置。小范围直接按日找齐并排序，大范围改走近期或用途。
    不适用条件：用试探上限截断实际检索结果。
    """
    if not (filters.since or filters.through):
        return ""
    driver = (
        "INDEXED BY route_by_event "
        if filters.date_by == "occurred"
        else "INDEXED BY route_by_known "
    )
    where, args = _dates(filters)
    marks = ",".join("?" for _ in scopes)
    wide = db.execute(
        "SELECT 1 FROM revisions e "
        + driver
        + f"WHERE e.route_scope IN ({marks}) AND "
        + " AND ".join(where)
        + " LIMIT 1 OFFSET 1024",
        (*scopes, *args),
    ).fetchone()
    return "" if wide else driver


def driver(filters):
    """功能名：选择单一范围的定位索引。适用条件：已排除稀疏日期。
    子功能：优先用途、记录日或发生日，连续区间依序号回查。
    不适用条件：拼接外部输入，或替代最终条件检查。
    """
    if filters.purpose:
        return "INDEXED BY route_by_purpose "
    if filters.since and filters.since == filters.through:
        return (
            "INDEXED BY route_by_event "
            if filters.date_by == "occurred"
            else "INDEXED BY route_by_known "
        )
    return "INDEXED BY route_identity "


def predicates(scopes, part, filters):
    """功能名：构造受限候选集的 SQL 条件。
    适用条件：仅对已登记的范围、部件和通过校验的日期用途使用。
    子功能：优先精确等值，日期含首尾，所有外部值只通过绑定参数传递。
    不适用条件：单独作为身份裁定或省略回表复查。
    """
    marks = ",".join("?" for _ in scopes)
    conditions = [f"e.route_scope IN ({marks})"]
    args = list(scopes)
    if part:
        conditions.append("e.route_part=?")
        args.append(part)
    if filters.purpose:
        conditions.extend(("e.route_purpose<>''", "e.route_purpose=?"))
        args.append(filters.purpose)
    dates, days = _dates(filters)
    return conditions + dates, args + days
