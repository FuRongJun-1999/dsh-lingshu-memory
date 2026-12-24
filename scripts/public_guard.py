"""Public text hygiene checks and the reviewed synthetic screenshot."""
from __future__ import annotations
import hashlib
import os
import pathlib
import re
import tomllib

if __package__:
    from .public_candidates import candidates
else:
    from public_candidates import candidates

ROOT = pathlib.Path(__file__).resolve().parents[1]
# .toml carries the packaging entry; it is scanned like the other text files.
TEXT_SUFFIXES = {".py", ".md", ".json", ".yml", ".yaml", ".txt", ".toml"}
# Patterns live in code; files are never printed when they contain a match.
POLICY_DENY = [("private_key", r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
               ("github_token", r"(?:gh[pousr]_)[A-Za-z0-9]{30,}"),
               ("long_api_token", r"\bsk-[A-Za-z0-9]{24,}"),
               ("session_dump", r"(?m)^\s*<session-transcript>")]
PRIVACY_DENY = [("private_drive", r"[A-Za-z]:[\\/](?:Users|program|dsh-home|代码评审)[\\/]"),
                ("private_unix_home", r"/(?:home|Users)/[^/\s]+/"),
                ("secret_assignment", r'''(?i)(?:api_key|access_token|password)\s*[:=]\s*["'][A-Za-z0-9_-]{16,}["']''')]

# The explicit package list is also the public text allowlist. A pattern,
# subdirectory or private file must never gain an exception via package-data.
def studio_files():
    with (ROOT / "pyproject.toml").open("rb") as stream:
        names = tomllib.load(stream)["tool"]["setuptools"]["package-data"]["lingshu.studio"]
    if not names or len(names) != len(set(names)) or any(
        not re.fullmatch(r"(?:index|managed|access)[.]html|[a-z][a-z0-9-]*[.](?:css|js)", name)
        for name in names
    ):
        raise ValueError("Invalid studio asset list")
    return frozenset("lingshu/studio/" + name for name in names)


STUDIO_FILES = studio_files()


def dsh_files():
    """功能名：限定公开的宿主脚本。适用条件：核对源码与安装包声明。
    子功能：只接受逐项列明的四个接入文件、独立 npm 包入口和原有测试入口。
    不适用条件：按扩展名或路径模式放行其他脚本。
    """
    with (ROOT / "pyproject.toml").open("rb") as stream:
        names = tomllib.load(stream)["tool"]["setuptools"]["package-data"]["lingshu.adapters"]
    if sorted(names) != ["dsh_check.mjs", "dsh_host.mjs", "dsh_plugin.mjs", "dsh_session.mjs"]:
        raise ValueError("Invalid DSH asset list")
    return frozenset("lingshu/adapters/" + name for name in names) | {
        "scripts/dsh_session.mjs", "tests/dsh_session.test.mjs",
        "scripts/dsh_npm/bridge.mjs", "scripts/dsh_npm/cli.mjs", "scripts/dsh_npm/index.mjs",
    }


DSH_FILES = dsh_files()

# 仅允许选样的四个文本源文件。成品、浏览器缓存和截图不在公开清单内。
DESIGN_FILES = frozenset(
    "docs/design/" + name for name in ("concept.html", "style.css", "preview.js", "render.mjs")
)

# Exact, manually reviewed capture of Session.practice(). No blanket image
# exception. The PNG contains only IHDR/IDAT/IEND chunks and no metadata.
ATLAS_CAPTURE = "docs/memory-atlas.png"
ATLAS_SHA256 = "37c25bfd0e11fb5383376f824310f0a2c9504726689bf215bc6052f8cc4fae61"


def public_files():
    return candidates(ROOT)


def main():
    errors = []
    try:
        files = public_files()
    except ValueError:
        print("FAIL: candidate_inventory")
        return True
    published = set(files)
    for p in files:
        rel = p.relative_to(ROOT).as_posix()
        parts = p.relative_to(ROOT).parts
        if ({"state", ".private", "originals"}.intersection(part.casefold() for part in parts[:-1])
                or p.name.casefold() in {"journal.json", "search-activity.json"}
                or p.name.casefold().startswith(("managed.sqlite3", "journal.sqlite3")) or parts[0] == ".zcode"
                or p.name == ".env" or p.name.startswith(".env.")):
            errors.append(("<local data>", "private_candidate"))
            continue
        if rel == ATLAS_CAPTURE:
            if p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest() != ATLAS_SHA256:
                errors.append((rel, "unreviewed_capture"))
            continue
        # 原生工程只开放规定目录内的 Rust 源码和依赖锁，继续执行下方的内容和隐私检查。
        native = rel in {
            "native/Cargo.lock", "native/build.rs", "native/installer/windows.nsi",
            "scripts/build_native.ps1", "scripts/verify_native_setup.ps1",
        } or re.fullmatch(
            r"native/(?:src|tests)/(?:[a-z][a-z0-9_]*/)*[a-z][a-z0-9_]*[.]rs", rel
        )
        if not native and p.suffix not in TEXT_SUFFIXES and p.name not in {"LICENSE", ".gitignore", ".gitattributes"} and rel not in DSH_FILES and rel not in STUDIO_FILES and rel not in DESIGN_FILES:
            errors.append((rel, "unapproved_file_type"))
            continue
        text = p.read_text(encoding="utf-8")
        if any(ord(c) < 32 and ord(c) not in (9, 10, 13) for c in text):
            errors.append((rel, "control_character"))
        for category, patterns in [("policy", POLICY_DENY), ("privacy", PRIVACY_DENY)]:
            for name, pattern in patterns:
                if re.search(pattern, text):
                    errors.append((rel, category + ":" + name))
        if p.suffix == ".md":
            for dest in re.findall(r"\]\(<([^>]+)>\)", text):
                if re.match(r"https?://", dest):
                    continue
                target = pathlib.Path(os.path.abspath(p.parent / dest.split("#", 1)[0]))
                if target not in published:
                    errors.append((rel, "broken_local_link:" + dest))
    for rel, kind in errors:
        print("FAIL:", rel, kind)
    if not errors:
        print("PASS: content + privacy scans; local links;", len(files), "public candidates")
    return bool(errors)

if __name__ == "__main__":
    raise SystemExit(main())
