"""本机单人 DSH 的个人库模板。主体和执行人由持有人签发，现场会话由宿主核准。"""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ..kernel.ledger import canonical, loads
from ..kernel.mandate import delegate
from ..kernel.model import check, key
from ..kernel.records import Reader
from .durability import check_local_file
from .issued_access import authority, load_policy

FORMAT = "lingshu-dsh-personal/1"
TTL = 8 * 3600


def draft(holder, source, *, host=None, profile=None, write=False):
    """功能名：生成一次性授权草案。适用条件：本机持有人已登记个人库执行人。
    子功能：冻结来源、宿主和读写上限；不指定宿主时只撤销该模板。不适用条件：代签、委派任务或扩大原权。"""
    state = holder.state()
    table, policy = authority(holder.home)
    check(
        holder.mode == "manage"
        and state["stamp"] == policy.stamp
        and source in policy.sessions,
        "personal",
    )
    info = table["governance"]
    templates = info.setdefault("personal", {})
    table["revision"] += 1
    info["at"] = datetime.now(timezone.utc).isoformat()
    if host is None:
        check(source in templates and profile is None and write is False, "personal")
        del templates[source]
        if not templates:
            del info["personal"]
        return policy.stamp, table, None
    subject = policy.sessions[source]
    operator, kind = delegate(info, source)
    scope = "self:" + subject
    check(
        source not in templates
        and source not in info.get("duties", {})
        and kind in ("ai", "service")
        and source in policy.audiences.get(scope, ())
        and type(write) is bool
        and (not write or source in policy.rights.get(scope, {}).get("write", ()))
        and host.is_absolute()
        and host.is_dir()
        and profile.is_absolute()
        and profile.is_dir(),
        "personal",
    )
    data = dict(
        format=FORMAT,
        account=policy.account,
        home=str(holder.home),
        dshRoot=str(host),
        profile=str(profile),
        subject=subject,
        operator=operator,
        source=source,
        recordScope=scope,
        write=write,
        nonce=secrets.token_hex(24),
    )
    templates[source] = dict(
        binding=hashlib.sha256(canonical(data).encode()).hexdigest(), write=write
    )
    return policy.stamp, table, data


def read_binding(path: Path):
    """功能名：复核模板原件。适用条件：启动或使用已签发个人库连接。
    子功能：校验文件类型、规范字节和摘要。不适用条件：取代宿主对实际会话的确认。"""
    check(path.is_absolute(), "binding")
    check_local_file(path)
    with path.open("rb") as f:
        raw = f.read(16385)
    check(len(raw) <= 16384, "binding")
    d = loads(raw)
    check(
        type(d) is dict
        and d.get("format") == FORMAT
        and canonical(d).encode() == raw
        and set(d)
        == {
            "account",
            "format",
            "home",
            "dshRoot",
            "profile",
            "subject",
            "operator",
            "source",
            "recordScope",
            "write",
            "nonce",
        }
        and all(
            key(d[k]) for k in ("subject", "account", "operator", "source", "nonce")
        )
        and all(
            type(d[k]) is str and Path(d[k]).is_absolute()
            for k in ("home", "profile", "dshRoot")
        )
        and d["recordScope"] == "self:" + d["subject"]
        and type(d["write"]) is bool,
        "binding",
    )
    return d, hashlib.sha256(raw).hexdigest()


def require_template(policy, source, fingerprint, account, subject, operator, write):
    """功能名：逐版核对模板。适用条件：已签发的个人库范围。
    子功能：核对绑定摘要、原登记、执行人和上限。不适用条件：会话私库、项目及复核。"""
    info = policy.governance or {}
    entry = info.get("personal", {}).get(source)
    check(
        policy.issued
        and policy.account == account
        and policy.sessions.get(source) == subject
        and entry == {"binding": fingerprint, "write": write}
        and info["operators"][source] == operator,
        "access",
    )


def descriptor(path, host):
    """功能名：重取个人库配置。适用条件：已批准且未停用。
    子功能：复核模板与安装目录。不适用条件：重新发证或变更模板。"""
    d, fingerprint = read_binding(path)
    check(str(host) == d["dshRoot"], "binding")
    policy = load_policy(Path(d["home"]), require_issued=True)
    require_template(
        policy,
        d["source"],
        fingerprint,
        d["account"],
        d["subject"],
        d["operator"],
        d["write"],
    )
    return dict(bindingFile=str(path), bindingSha256=fingerprint, write=d["write"])


@dataclass(frozen=True, repr=False, kw_only=True)
class PersonalReader(Reader):
    """只允许一次经宿主核准的个人库连接，保留真实会话号。"""

    source: str
    fingerprint: str
    writable: bool
    expires: float
    deadline: float
    path: Path

    def check(self, policy):
        """功能名：复核临时身份。适用条件：每次受管事务前后。
        子功能：拒绝过期、换版、停用、重号及操作者变化。不适用条件：永久登记会话或借用源会话的私有范围。"""
        check(self.stamp == policy.stamp, "stale_access")
        check(
            time.time() < self.expires
            and time.monotonic() < self.deadline
            and self.session not in policy.sessions
            and self.session not in policy.retired,
            "access",
        )
        require_template(
            policy,
            self.source,
            self.fingerprint,
            self.account,
            self.subject,
            self.operator,
            self.writable,
        )
        check(
            delegate(policy.governance, self.source)
            == (self.operator, self.operator_kind),
            "access",
        )

    def scopes(self, policy):
        """功能名：限制范围。适用条件：模板连接。子功能：仅本人库。不适用条件：自动包含同名私有会话。"""
        self.check(policy)
        return ("self:" + self.subject,)

    def allowed(self, policy, scope, right):
        """功能名：限制动作。适用条件：当前模板。子功能：最多继承本人库写权。不适用条件：复核与迁入。"""
        return scope in self.scopes(policy) and right == "write" and self.writable

    def check_file(self):
        """功能名：复查本机入口。适用条件：每笔事务。子功能：丢失或替换即停。不适用条件：用删除文件代替撤权。"""
        check(read_binding(self.path)[1] == self.fingerprint, "binding")


def reader(
    home, account, subject, session, policy, *, path, fingerprint, stamp, until, write
):
    """功能名：为本次私有标准流建立身份。适用条件：宿主已核现场及一次审批。
    子功能：固定实际会话、绝对到期时间和单调时限。不适用条件：模型提供参数、外部登录或自动续期。"""
    data, actual = read_binding(path)
    remaining = until / 1000 - time.time()
    check(
        0 < remaining <= TTL
        and actual == fingerprint
        and stamp == policy.stamp
        and data["home"] == str(home)
        and data["account"] == account
        and data["subject"] == subject
        and data["write"] is write,
        "binding",
    )
    sid = data["source"]
    require_template(policy, sid, actual, account, subject, data["operator"], write)
    actor = PersonalReader(
        account,
        subject,
        session,
        stamp,
        *delegate(policy.governance, sid),
        source=sid,
        fingerprint=actual,
        writable=write,
        expires=until / 1000,
        deadline=time.monotonic() + remaining,
        path=path,
    )
    actor.check(policy)
    return actor
