"""Produce release evidence artifacts for specification obligations (C01-C10)."""
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "release-evidence"
PRODUCER = "记录单元-灵枢(编排)"
REVIEWER = "验证单元-gpt-6.2-sol"

ITEMS = {
    "C01": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_api.py"],
        "inject": [("spec/api.schema.json", '"additionalProperties": false', '"additionalProperties": true', 1)],
        "note": "unknown-field rejection: one schema node relaxed to accept extra properties",
    },
    "C02": {
        "argv": ["python", "-X", "utf8", "-B", "scripts/spec_tree.py"],
        "inject": [("spec/core.json", '"status": "design-development"', '"status": "design-development "', 1)],
        "note": "byte-level spec inventory check: one trailing space inside a tracked spec file",
    },
    "C03": {
        "argv": ["python", "-X", "utf8", "-B", "scripts/context_acceptance.py"],
        "inject": [("spec/context_acceptance.json", '"verdict": "ISOLATED_ACCEPTED"', '"verdict": "ISOLATED_ACCEPTED "', 1)],
        "note": "complete specification digest: one byte added to the isolated acceptance snapshot",
    },
    "C04": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_propagation_preview.py"],
        "line_edits": [("framework/propagation_preview.py", "if current!=ref:", "            if False:")],
        "note": "derived downstream inheritance: stale or dangling intermediates are no longer dropped",
    },
    "C05": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_causal_path.py"],
        "line_edits": [("framework/causal_path.py", "if current is None or current!=candidate:", "            if current is None:")],
        "note": "invalid-record isolation: a stale revision along the route is no longer dropped",
    },
    "C06": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_conditions.py"],
        "line_edits": [("framework/conditions.py", "            saw_defer = True", "            pass")],
        "note": "policy tightening: unknown-vs-unknown stops deferring and can collapse to MATCH",
    },
    "C07": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_read_status.py"],
        "line_edits": [("framework/read_status.py", "if not integer(now) or now >= actor['expires_at']:", "if not integer(now):")],
        "note": "status evidence: the expired-actor guard is removed",
    },
    "C08": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_write_token.py"],
        "line_edits": [("framework/write_token.py", "return WriteDecision('query_only' if intent['fingerprint'] == fp else 'conflict', fp)",
                        "return WriteDecision('query_only', fp)")],
        "note": "idempotency: a different fingerprint is no longer a conflict",
    },
    "C09": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_read_edges.py"],
        "line_edits": [("framework/read_edges.py", "if not allowed(edge.target) or edge.relation == 'unknown':", "if not allowed(edge.target):")],
        "note": "edge revocation: unknown relations are no longer omitted",
    },
    "R01": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_read_search.py"],
        "docker": True,
        "line_edits": [("framework/read_search.py", "            if not model.can_read(key, view.nodes, tenant=actor['tenant'], principal=actor['principal'], clearance=actor['clearance']):", "            if False:")],
        "note": "installation governance and filtering: the can_read gate in both search paths is disabled",
    },
    "R02": {
        "argv": ["python", "-X", "utf8", "-B", "scripts/docker_process_lab.py"],
        "line_edits": [("shadow_runtime/store.py", '            {"commit_status": "unknown", "fingerprint": fp, "history_complete": False,',
                        '            {"commit_status": "committed", "fingerprint": fp, "history_complete": False,')],
        "note": "kill-point honesty: the pre-replace intent record claims the write was committed",
    },
    "R03": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_api.py"],
        "docker": True,
        "line_edits": [("framework/api.py", '    if not history_complete or commit_status == "unknown": return "query_only"', '    if not history_complete: return "query_only"')],
        "note": "honest unknown: an unknown commit status is no longer forced to query_only",
    },
    "R04": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_lifecycle.py"],
        "docker": True,
        "line_edits": [("sandbox_runtime/lifecycle.py", '        if req["durability_request"] == "power":', '        if False:')],
        "note": "strict persistence: the sandbox no longer rejects a power request on an unsupported platform",
    },
    "R09": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_read_search.py"],
        "docker": True,
        "line_edits": [("framework/read_search.py", "    end = offset + req['limit']", "    end = offset + 999")],
        "note": "fixed query budget: the page end ignores the requested limit",
    },
    "R05": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_govern_recovery_plan.py"],
        "docker": True,
        "line_edits": [("framework/govern.py", "if action in ('change_policy', 'correct_revision'):", "            if False:")],
        "note": "governance history: policy and revision-correct checks skipped for change_policy/correct_revision",
    },
    "R06": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_lifecycle.py"],
        "docker": True,
        "line_edits": [("framework/model.py", "        return self._entries.get((graph_epoch, tenant, node_id, revision, content_sha))",
                        "        return self._entries.get((0, tenant, node_id, revision, content_sha))"),
                       ("framework/model.py", "        self._entries[(graph_epoch, tenant, node_id, revision, content_sha)] = decision",
                        "        self._entries[(0, tenant, node_id, revision, content_sha)] = decision")],
        "note": "epoch cache isolation: the graph epoch is dropped from the decision-cache key",
    },
    "R07": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_audit_failure_receipt.py"],
        "docker": True,
        "line_edits": [("shadow_runtime/audit.py", 'if info["state"] not in ("ok", "missing"):', 'if info["state"] not in ("ok", "missing", "partial"):')],
        "note": "audit integrity: a partially written audit row stops raising AUDIT_CORRUPTED",
    },
    "R08": {
        "argv": ["python", "-X", "utf8", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_migration.py"],
        "docker": True,
        "line_edits": [("framework/migration.py", 'if value["default"] != "reject" or len(rows) != len(expected): raise ValueError("INVENTORY_DRIFT")',
                        'if False: raise ValueError("INVENTORY_DRIFT")')],
        "note": "legacy inventory: default-decision drift is no longer rejected",
    },
    "C10": {
        "argv": ["python", "-X", "utf8", "-B", "scripts/public_guard.py"],
        "inject": [("README.md", "许可证：[MIT](<LICENSE>)。", "许可证：[MIT](<LICENSE>)。\n\n本机路径：" + "D:" + chr(92) + "代码评审" + chr(92) + "secret.txt\n", 1)],
        "note": "public-surface scan: one local absolute path appended to README",
    },
}


IMAGE = "python:3.11-slim"


def docker_argv(argv, cwd, name):
    return ["docker", "run", "--rm", "--name", name, "--pull", "never", "--network", "none",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65534:65534",
            "--pids-limit", "64", "--memory", "512m", "--env", "PYTHONUTF8=1",
            "--mount", "type=bind,source=%s,target=/exercise" % cwd, "--workdir", "/exercise",
            IMAGE] + list(argv)


def run(argv, cwd, docker=False, name="lingshu-evidence"):
    real = docker_argv(argv, cwd, name) if docker else argv
    proc = subprocess.run(real, cwd=None if docker else str(cwd), shell=False, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=900,
                          env=dict(os.environ, PYTHONUTF8="1", GIT_OPTIONAL_LOCKS="0"))
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    label = (["docker", argv[0]] + list(argv[-3:])) if docker else argv
    return {"argv": label, "exit_code": proc.returncode, "output": out[-1200:] or "(empty)"}


def materialize(destination):
    raw = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=str(ROOT), shell=False,
                         capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        archive.extractall(destination, filter="data")
    env = dict(os.environ, PYTHONUTF8="1", GIT_OPTIONAL_LOCKS="0",
               GIT_AUTHOR_NAME="evidence", GIT_AUTHOR_EMAIL="evidence@local",
               GIT_COMMITTER_NAME="evidence", GIT_COMMITTER_EMAIL="evidence@local")
    for argv in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-qm", "candidate snapshot"]):
        subprocess.run(argv, cwd=str(destination), shell=False, capture_output=True, env=env, check=True)
    digests = {}
    for path in sorted(destination.rglob("*")):
        if path.is_file():
            name = str(path.relative_to(destination)).replace(os.sep, "/")
            digests[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    data_sha = hashlib.sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest()
    policy = b"".join((ROOT / name).read_bytes() for name in ("docs/ACCEPTANCE.md", "scripts/spec-tree.lock.json"))
    return data_sha, hashlib.sha256(policy).hexdigest()


def apply_line_edit(directory, path, old_line, new_line):
    target = directory / path
    raw = target.read_text(encoding="utf-8")
    lines = raw.splitlines(keepends=True)
    exact = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == old_line]
    if exact:
        indexes = exact
    else:
        stripped = old_line.strip()
        loose = [i for i, line in enumerate(lines) if line.strip() == stripped]
        if len(loose) != 1:
            raise ValueError("line anchor ambiguous or missing: %s :: %s (%d hits)" % (path, old_line[:60], len(loose)))
        indexes = loose
    for index in indexes:
        ending = lines[index][len(lines[index].rstrip("\r\n")):]
        lines[index] = new_line + ending
    target.write_text("".join(lines), encoding="utf-8", newline="")


def apply_injection(directory, path, old, new, expected):
    target = directory / path
    text = target.read_text(encoding="utf-8")
    hits = text.count(old)
    if hits < expected:
        raise ValueError("injection anchor missing: %s (%d hits)" % (path, hits))
    target.write_text(text.replace(old, new, expected), encoding="utf-8", newline="\n")


def scope_of(ident):
    if ident.startswith("C"):
        return "specification"
    return "production-power" if ident == "R04" else "production"


def write_artifact(ident, candidate, data_sha, policy_sha, runs):
    body = {"id": ident, "candidate": candidate, "scope": scope_of(ident), "data_sha": data_sha,
            "policy_sha": policy_sha, "producer": PRODUCER, "reviewer": REVIEWER, "runs": runs}
    payload = json.dumps(body, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(payload).hexdigest()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / (digest + ".json")).write_bytes(payload)
    return digest


def main(argv):
    candidate = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(ROOT), capture_output=True,
                               text=True, shell=False).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=str(ROOT), capture_output=True,
                           text=True, shell=False).stdout.strip()
    if dirty and "--allow-dirty" not in argv:
        print("REFUSED: working tree is dirty; evidence must bind a committed candidate")
        return 2
    only = None
    for flag in argv:
        if flag.startswith("--only="):
            only = {item for item in flag.split("=", 1)[1].split(",") if item}
    results = {}
    for ident, recipe in ITEMS.items():
        if only and ident not in only:
            continue
        with tempfile.TemporaryDirectory(prefix="lingshu-evidence-") as temp:
            directory = Path(temp)
            data_sha, policy_sha = materialize(directory)
            docker = bool(recipe.get("docker"))
            baseline = run(recipe["argv"], directory, docker=docker)
            if baseline["exit_code"] != 0:
                results[ident] = {"verdict": "DEFER", "why": "baseline did not pass", "run": baseline}
                continue
            originals = {}
            try:
                for path, old, new, count in recipe.get("inject", []):
                    originals[path] = (directory / path).read_bytes()
                    apply_injection(directory, path, old, new, count)
                for path, old_line, new_line in recipe.get("line_edits", []):
                    originals.setdefault(path, (directory / path).read_bytes())
                    apply_line_edit(directory, path, old_line, new_line)
                injected = run(recipe["argv"], directory, docker=docker)
            finally:
                for path, data in originals.items():
                    (directory / path).write_bytes(data)
            restored = run(recipe["argv"], directory, docker=docker)
            ok = injected["exit_code"] != 0 and restored["exit_code"] == 0
            results[ident] = {"verdict": "PASS" if ok else "DEFER",
                              "why": "" if ok else "injection did not fail or restore did not pass"}
            if ok:
                runs = {"baseline": baseline, "injected": injected, "restored": restored}
                results[ident]["evidence_sha"] = write_artifact(ident, candidate, data_sha, policy_sha, runs)
                results[ident]["data_sha"] = data_sha
                results[ident]["policy_sha"] = policy_sha
    print(json.dumps({"candidate": candidate, "items": results}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
