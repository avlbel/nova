"""First-parent changes to regular .nova files. Run inside a Nova checkout."""
from functools import cache
import hashlib
import os
import re
import subprocess


BASE = "f5d751b5a78d334566afaecf7820db9fdc486bdb"  # excluded
TIP = "8752691b77b8a9f67bdbc8e2722d79eff0bf0f57"   # included


def _git(*args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args],
        env=dict(os.environ, GIT_NO_LAZY_FETCH="1"))


@cache
def blob(oid: str) -> bytes:
    if not re.fullmatch("[0-9a-f]{40}", oid):
        raise ValueError(f"expected a full SHA-1 object id: {oid!r}")
    data = _git("cat-file", "blob", oid)
    header = f"blob {len(data)}\0".encode("ascii")
    if hashlib.sha1(header + data, usedforsecurity=False).hexdigest() != oid:
        raise ValueError(f"blob hash mismatch: {oid}")
    data.decode("utf-8")
    return data


def _chain():
    rows = _git("rev-list", "--parents", "--first-parent", "--reverse",
                f"{BASE}..{TIP}", "--").decode("ascii").splitlines()
    parent = BASE
    result = []
    for row in rows:
        fields = row.split()
        if len(fields) < 2 or fields[1] != parent:
            raise ValueError(f"incomplete first-parent chain after {parent}")
        result.append((fields[0], parent))
        parent = fields[0]
    if parent != TIP:
        raise ValueError(f"missing history up to {TIP}")
    return result


def history():
    """Yield (commit, parent, [(path, old_oid | None, new_oid | None), ...])."""
    for commit, parent in _chain():
        # Explicit tree pair even at merges. NUL separates raw paths, including LF.
        raw = _git("diff-tree", "-r", "-z", "--raw", "--no-commit-id",
                   "--no-abbrev", "--no-renames", "--no-relative",
                   "--no-ext-diff", "--no-textconv", "--ignore-submodules=none",
                   parent, commit, "--").split(b"\0")
        if raw.pop() or len(raw) % 2:
            raise ValueError(f"truncated raw diff at {commit}")
        changes = {}
        for header, path in zip(raw[::2], raw[1::2]):
            if not path.endswith(b".nova"):
                continue
            mode1, mode2, oid1, oid2, status = header.decode("ascii").split()
            if not mode1.startswith(":") or status not in {"A", "D", "M", "T"}:
                raise ValueError(f"unexpected diff at {commit}: {header!r}")
            # A transition to a symlink removes the ordinary file and vice versa.
            old = oid1 if mode1[1:] in ("100644", "100755") else None
            new = oid2 if mode2 in ("100644", "100755") else None
            if old == new:
                continue
            if path in changes:
                raise ValueError(f"duplicate path at {commit}: {path!r}")
            changes[path] = old, new
        if changes:
            yield commit, parent, [(p.decode("utf-8"), *changes[p])
                                   for p in sorted(changes)]
