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
    "C10": {
        "argv": ["python", "-X", "utf8", "-B", "scripts/public_guard.py"],
        "inject": [("README.md", "许可证：[MIT](<LICENSE>)。", "许可证：[MIT](<LICENSE>)。\n\n本机路径：" + "D:" + chr(92) + "代码评审" + chr(92) + "secret.txt\n", 1)],
        "note": "public-surface scan: one local absolute path appended to README",
    },
}


def run(argv, cwd):
    proc = subprocess.run(argv, cwd=str(cwd), shell=False, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          env=dict(os.environ, PYTHONUTF8="1", GIT_OPTIONAL_LOCKS="0"))
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return {"argv": argv, "exit_code": proc.returncode, "output": out[-1200:] or "(empty)"}


def materialize(destination):
    raw = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=str(ROOT), shell=False,
                         capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        archive.extractall(destination, filter="data")
    digests = {}
    for path in sorted(destination.rglob("*")):
        if path.is_file():
            name = str(path.relative_to(destination)).replace(os.sep, "/")
            digests[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    data_sha = hashlib.sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest()
    policy = b"".join((ROOT / name).read_bytes() for name in ("docs/ACCEPTANCE.md", "scripts/spec-tree.lock.json"))
    return data_sha, hashlib.sha256(policy).hexdigest()


def apply_injection(directory, path, old, new, expected):
    target = directory / path
    text = target.read_text(encoding="utf-8")
    hits = text.count(old)
    if hits < expected:
        raise ValueError("injection anchor missing: %s (%d hits)" % (path, hits))
    target.write_text(text.replace(old, new, expected), encoding="utf-8", newline="\n")


def write_artifact(ident, candidate, data_sha, policy_sha, runs):
    body = {"id": ident, "candidate": candidate, "scope": "specification", "data_sha": data_sha,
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
    results = {}
    for ident, recipe in ITEMS.items():
        with tempfile.TemporaryDirectory(prefix="lingshu-evidence-") as temp:
            directory = Path(temp)
            data_sha, policy_sha = materialize(directory)
            baseline = run(recipe["argv"], directory)
            if baseline["exit_code"] != 0:
                results[ident] = {"verdict": "DEFER", "why": "baseline did not pass", "run": baseline}
                continue
            originals = {}
            try:
                for path, old, new, count in recipe["inject"]:
                    originals[path] = (directory / path).read_bytes()
                    apply_injection(directory, path, old, new, count)
                injected = run(recipe["argv"], directory)
            finally:
                for path, data in originals.items():
                    (directory / path).write_bytes(data)
            restored = run(recipe["argv"], directory)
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
