"""只读迁入已停写的旧影子库副本。冻结工具只写隔离临时账本，真实提交走现行工作台。"""

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.shadow_archive import snapshot  # noqa: E402
from lingshu.adapters.durability import check_directory, check_local_file  # noqa: E402
from lingshu.adapters.journal import MAX_BYTES, LOCAL_SCOPE, local_store  # noqa: E402
from lingshu.kernel.ledger import Ledger, canonical, loads  # noqa: E402
from lingshu.kernel.model import Rejected, check  # noqa: E402


def _token(source, target, manifest, changes):
    """功能名：延用旧迁入回执的计算口径。
    适用条件：经固定版本工具核验的单批摘录。
    子功能：绑定两端路径、清单和原件有效期。同一批已写入旧版时也能复查。
    不适用条件：从原文相似或标题相同推断两次操作相同。
    """
    rows = [
        (
            c.note.id,
            c.note.source,
            c.note.occurred.isoformat(),
            c.note.until.isoformat(),
        )
        for c in changes
    ]
    binding = [str(source), str(target), manifest, rows]
    return "legacy-" + sha256(canonical(binding).encode()).hexdigest()


def _collect(source):
    """功能名：隔离提取历史摘录。
    适用条件：已停写、具有完整 Git 历史。
    子功能：旧工具只接触副本和临时空账本。核对临时回执、清单和完整提交后取回同一批变更。
    不适用条件：向冻结程序提供日常工作台路径，或从未核验的文件直接导入。
    """
    with snapshot() as base:
        target = (base / "handoff").resolve()
        target.mkdir(mode=0o700)
        path = target / "journal.json"
        path.write_bytes(Ledger(LOCAL_SCOPE).dump().encode())
        command = [
            sys.executable,
            "-I",
            "-X",
            "utf8",
            "-B",
            "scripts/import_shadow.py",
            "--source",
            str(source),
            "--workspace",
            str(target),
        ]
        preview = loads(subprocess.check_output(command, cwd=base).decode("utf8"))
        check(preview["status"] == "preview", "preview")
        result = loads(
            subprocess.check_output(
                [*command, "--confirm=" + preview["plan"]], cwd=base
            ).decode("utf8")
        )
        check_local_file(path)
        check(path.stat().st_size <= MAX_BYTES, "journal_limit")
        log = Ledger.load(path.read_bytes().decode("utf8"), LOCAL_SCOPE)
        check(
            result["status"] == "imported"
            and len(log.commits) == 1
            and result["receipt"] == log.head,
            "handoff",
        )
        batch = log.commits[0]
        manifest = source / "manifest.json"
        check_local_file(manifest)
        check(manifest.stat().st_size <= 128 * 1024 * 1024, "source_limit")
        stamp = sha256(manifest.read_bytes()).hexdigest()
        check(
            batch.token == _token(source, target, stamp, batch.changes),
            "source_changed",
        )
        return batch, stamp


def transfer(source, workspace, confirm):
    """功能名：将旧摘录交给现行工作台。
    适用条件：明确两端路径，正式提交前另行确认。
    子功能：在真实目录重算原令牌和预检摘要，按当前末端提交并复查。旧回执不会产生第二份摘录。
    不适用条件：0.12.x、受管账户、自动批准或覆盖已有历史。
    """
    check_directory(source)
    check_directory(workspace)
    source, workspace = source.resolve(), workspace.resolve()
    check(
        not source.is_relative_to(workspace) and not workspace.is_relative_to(source),
        "overlap",
    )
    store = local_store(workspace)
    check(store.markdown, "markdown_upgrade_required")
    log = store.read()
    batch, stamp = _collect(source)
    token = _token(source, workspace, stamp, batch.changes)
    kwargs = dict(expected=log.head, token=token, known=batch.known)
    candidate, receipt = log.append(batch.changes, **kwargs)
    check(len(candidate.dump().encode()) <= MAX_BYTES, "journal_limit")
    anchor = log.head
    if receipt.duplicate:
        anchor = Ledger(LOCAL_SCOPE, log.commits[: receipt.revision - 1]).head
    plan = sha256(canonical([token, anchor]).encode()).hexdigest()
    check(confirm is None or confirm == plan, "plan_changed")
    result = dict(count=len(batch.changes), head=log.head, plan=plan, status="preview")
    if receipt.duplicate:
        return dict(result, status="already_imported", receipt=receipt.digest)
    if confirm is None:
        return result
    written = store.write(batch.changes, **kwargs)
    check(
        written.digest == receipt.digest and store.read().includes(written.digest),
        "verify",
    )
    return dict(result, status="imported", receipt=written.digest)


def main():
    """功能名：接收离线参数。
    适用条件：受信任的持有人终端。
    子功能：只输出摘要、数量和状态。
    不适用条件：自动切换服务或输出私人正文。
    """
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--confirm")
    args = parser.parse_args()
    try:
        print(canonical(transfer(args.source, args.workspace, args.confirm)))
        return 0
    except Rejected as exc:
        print(
            canonical(dict(error="import_rejected", reason=str(exc))), file=sys.stderr
        )
    except subprocess.CalledProcessError:
        pass  # 固定工具已向终端输出脱敏的失败原因。
    except (
        OSError,
        ValueError,
        RuntimeError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
    ):
        print(
            "迁入中止。请核对冻结源码与目录，见 docs/SINGLE_JOURNAL.md。",
            file=sys.stderr,
        )
    return 2


if __name__ == "__main__":
    sys.exit(main())
