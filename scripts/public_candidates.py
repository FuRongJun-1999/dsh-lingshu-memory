"""One inventory for the local worktree checks, also usable on exported trees."""

import os
from pathlib import Path
import stat
import subprocess


def _archive(root: Path):
    # Without repository metadata nothing can be assumed unpublished.
    def fail(error):
        raise error

    for base, dirs, names in os.walk(root, onerror=fail, followlinks=False):
        for name in dirs:
            _check_link(Path(base) / name)
        for name in names:
            yield Path(base) / name


def _check_link(path: Path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("link in public candidates")


def _checkout(root: Path):
    # --exclude-standard affects only the untracked side. Even git add -f
    # under an ignored directory must be reviewed. NUL preserves file names.
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=root, capture_output=True, timeout=60, check=True,
    )
    checked = set()
    for raw in result.stdout.split(b"\0"):
        if not raw:
            continue
        path = root / os.fsdecode(raw)
        if not path.is_relative_to(root) or ".." in path.parts:
            raise ValueError("candidate outside checkout")
        for parent in reversed(path.relative_to(root).parents):
            if parent != Path(".") and parent not in checked:
                _check_link(root / parent)
                checked.add(parent)
        yield path


def candidates(root: Path) -> list[Path]:
    """Validate the working files, not historical blobs or other worktrees."""
    try:
        # A linked worktree stores a file at .git, a clone stores a directory.
        paths = _checkout(root) if os.path.lexists(root / ".git") else _archive(root)
        result = set()
        for path in paths:
            _check_link(path)
            if not path.is_file():
                raise ValueError("candidate is not a regular file")
            result.add(path)
        return sorted(result)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("candidate_inventory") from exc
