"""独立持有人入口的本机密钥与受管账户。密钥路径和账户绝不取自浏览器。"""

import hashlib
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path

from ..kernel.access_plan import changes, compile_plan, empty, rows
from ..kernel.model import check, key
from . import issued_access, record_store
from .durability import _open_local, _write_all, check_directory, check_local_file


def _location(home, path):
    """功能名：验证独立密钥位置。适用条件：启动人指定两个绝对本机路径。
    子功能：检查目录与文件类型、解析后位置和账户目录边界。不适用条件：替操作者管理系统 ACL。
    """
    check(
        isinstance(home, Path)
        and isinstance(path, Path)
        and home.is_absolute()
        and path.is_absolute()
        and ".." not in (*home.parts, *path.parts)
        and ":" not in path.name
        and not str(path).startswith(("//", "\\\\")),
        "key_path",
    )
    check_directory(home)
    check_local_file(path)
    check(not path.resolve().is_relative_to(home.resolve()), "key_path")


def check_joint_reader(store, workspace, owner, key_file):
    """功能名：复核持有人双库查阅。适用条件：可信终端显式挂载两个本机目录。
    子功能：检查本人范围、人类执行人、持有人凭据和授权版本，排除任务委派。
    不适用条件：不允许同名自动挂载、扩大受众或借复核权查看个人资料。
    """
    actor = store.actor
    with record_store.transaction(store.home, actor) as (_, policy):
        check_holder(store, policy, owner, key_file)
        _location(workspace, key_file)
        check(
            not workspace.resolve().is_relative_to(store.home.resolve())
            and not store.home.resolve().is_relative_to(workspace.resolve()),
            "selection",
        )


def check_holder(store, policy, owner, key_file):
    """功能名：锁内复核本人资格。适用条件：受管事务已核对当前授权版本。
    子功能：核对实际人、主体、持有人、本人范围和独立凭据。不适用条件：推断写权或任务委派。
    """
    actor = store.actor
    info = policy.governance
    check(
        info is not None
        and actor.operator_kind == "human"
        and owner == actor.subject == actor.operator == info["holder"]
        and "self:" + actor.subject in actor.scopes(policy)
        and actor.session not in info.get("duties", {}),
        "access",
    )
    _location(store.home, key_file)
    issued_access.prove_holder(info, _read_key(key_file))


def _read_key(path):
    """功能名：从本机文件取持有人密钥。适用条件：已登记持有人重新打开授权台。
    子功能：限制长度，拒绝链接和开放给其他系统用户的 Unix 密钥。不适用条件：明文聊天密码或在线凭据。
    """
    check(path.is_file(), "holder_key")
    fd = _open_local(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as stream:
        if os.name == "posix":
            metadata = os.fstat(fd)
            check(
                metadata.st_mode & 0o077 == 0 and metadata.st_uid == os.geteuid(),
                "holder_key",
            )
        value = stream.read(33)
    check(len(value) == 32, "holder_key")
    return value


def _create_key(path, secret):
    """功能名：独占保存新密钥。适用条件：只在持有人通过终端批准首次登记后调用。
    子功能：保存随机密钥并立即回读比对。不适用条件：覆盖密钥、打印秘密或推断持有人身份。
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = _open_local(path, flags)
    try:
        _write_all(fd, secret)
        os.fsync(fd)
    finally:
        os.close(fd)
    check(secrets.compare_digest(_read_key(path), secret), "holder_key")


def finish(home, account, holder, key_file, stamp):
    """功能名：在本机终端恢复已确认的回执。适用条件：持有人另存原审批摘要和独立密钥。
    子功能：限制文件位置、原账户及现存账本。不适用条件：换钥、创建空库或强制认可最新头。
    """
    _location(home, key_file)
    return issued_access.finish_receipt(
        home,
        account,
        holder,
        stamp,
        _read_key(key_file),
        lambda: record_store.check_handover(home, account),
    )


class LocalAuthority:
    """一个受信终端、一个账户、一位持有人。首次登记必须由账户管理员显式启动。"""

    def __init__(self, home, account, holder, key_file, *, mode="manage"):
        """功能名：固定授权台身份。适用条件：受信本机操作员已经独立确认账户归属。
        子功能：区分空库新建、旧签发表接管和已登记持有人管理。启动不签发。
        不适用条件：把普通会话、工作台或 AI 设计者升级为管理员。
        """
        _location(home, key_file)
        check(
            key(account) and key(holder) and mode in ("new", "enroll", "manage"),
            "binding",
        )
        self.home, self.account, self.holder, self.path = (
            home,
            account,
            holder,
            key_file,
        )
        self.mode = mode
        if mode == "manage":
            self._key = _read_key(key_file)
        else:
            check(not key_file.exists(), "key_exists")
            self._key = secrets.token_bytes(32)
        self._current()

    def _fresh(self):
        """功能名：核对空账户。适用条件：要求从零创建目录内第一份签发。
        子功能：只容许发证锁文件。不适用条件：将残缺的旧账本视为空库。
        """
        check(
            all(p.name == issued_access.LOCK for p in self.home.iterdir()), "occupied"
        )

    def _current(self):
        """功能名：核验底稿。适用条件：首次打开、刷新或预览草案。
        子功能：核对账户、持有人文件和登记模式，保留原表。不适用条件：隐式接管、故障降级或改名换人。
        """
        _location(self.home, self.path)
        if self.mode != "manage":
            check(not self.path.exists(), "key_exists")
        if self.mode == "new":
            self._fresh()
            return empty(self.account), None
        table, policy = issued_access.authority(self.home)
        check(policy.account == self.account, "account")
        info = policy.governance
        if self.mode == "enroll":
            check(info is None, "already_enrolled")
        else:
            check(info is not None, "enroll_required")
            check(info["holder"] == self.holder, "holder")
            issued_access.prove_holder(info, _read_key(self.path))
            issued_access.prove_holder(info, self._key)
        return table, policy

    def state(self):
        """功能名：生成持有人可编辑视图。适用条件：当前本机凭据仍有效。
        子功能：仅返回当前会话、类别、范围上限、撤回计数及版本。不适用条件：导出密钥、正文或停用名单。
        """
        table, policy = self._current()
        active = table["sessions"].keys()
        ceilings = (
            {}
            if policy is None
            else {
                scope: sorted(policy.ceilings[scope] & active)
                for scope in policy.audiences
                if scope in policy.ceilings
            }
        )
        return dict(
            mode=self.mode,
            holder=self.holder,
            account=self.account,
            public=table["public"],
            revision=table["revision"],
            stamp=policy.stamp if policy else None,
            rows=list(rows(table).values()),
            ceilings=ceilings,
            withdrawals=sum(map(len, table["withdrawn"].values())),
            proposed=table.get("governance", {}).get("at"),
        )

    def preview(self, stamp, draft):
        """功能名：冻结授权提案。适用条件：本人提交基于当前版的完整编辑结果。
        子功能：逐项编译，复用签发层约束，计算准确差异。不适用条件：提前生效或用客户端计算替代复核。
        """
        base, policy = self._current()
        check(stamp == (policy.stamp if policy else None), "stale_access")
        table = compile_plan(
            base,
            draft,
            holder=self.holder,
            fingerprint=hashlib.sha256(self._key).hexdigest(),
            at=datetime.now(timezone.utc).isoformat(),
        )
        delta = changes(base, table)
        result = issued_access.issue(
            self.home,
            table,
            expected=stamp,
            owner_key=self._key,
            preview=True,
            allow_replay=False,
            guard=self._guard,
        )
        view = dict(
            account=self.account,
            holder=self.holder,
            revision=result.revision,
            stamp=result.stamp,
            mode=self.mode,
            public=table["public"],
            changes=delta,
            total=len(result.sessions),
            notice=result.capacity["notice"],
        )
        return table, view

    def _guard(self):
        """功能名：发布前检查并发状态。适用条件：签发层已持有同一账户锁。
        子功能：核对本机密钥位置、数据库归属与暂存批次。不适用条件：修复未完成的导入。
        """
        _location(self.home, self.path)
        if self.mode == "new":
            self._fresh()
        else:
            record_store.check_handover(self.home, self.account)
        if self.mode == "manage":
            check(secrets.compare_digest(_read_key(self.path), self._key), "holder_key")
        else:
            check(not self.path.exists(), "key_exists")

    def confirm(self, table, expected):
        """功能名：执行终端已确认的原案。适用条件：持有人在期限内批准本次版本及全部变动。
        子功能：重新检查当前版、密钥和账本，调用原签发器，必要时初始化全新受管库。
        不适用条件：接受网络参数、自动切换日常宿主或重置既有资料。
        """
        _, current = self._current()
        check(expected == (current.stamp if current else None), "stale_access")
        check(
            table["account"] == self.account
            and table["governance"]["holder"] == self.holder,
            "holder",
        )

        def before_publish():
            """功能名：落实首次登记前提。适用条件：发证锁内完成全部政策核验后。
            子功能：再次核对现场，仅首次登记独占写出密钥。不适用条件：在浏览器预览时落盘。
            """
            self._guard()
            if self.mode != "manage":
                _create_key(self.path, self._key)
            if self.mode == "new":
                record_store._create_vault(self.home, self.account)

        active = issued_access.issue(
            self.home,
            table,
            expected=expected,
            owner_key=self._key,
            allow_replay=False,
            guard=before_publish,
        )
        self.mode = "manage"
        return active
