"""Model cat + GNU diff -u, two independent command and response token streams.

Labels remove filesystem timestamps and preserve the requested names. The
paths are metadata only. The inputs are text snapshots, never shell commands.
"""
from collections import deque
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


HUNK = re.compile(rb"@@ -([0-9]+)(?:,([0-9]+))? \+([0-9]+)(?:,([0-9]+))? @@")
NO_LF = b"\\ No newline at end of file"


def restore(before: bytes, delta: bytes, old: str, new: str) -> bytes:
    """Apply just this deterministic unified format in memory, without fuzz."""
    if not delta:
        return before
    header = f"--- {old}\n+++ {new}\n".encode("ascii")
    if not delta.startswith(header) or not delta.endswith(b"\n"):
        raise ValueError("unexpected diff headers or missing LF")
    rows = deque(delta[len(header):-1].split(b"\n"))
    # Split only on LF. A CR, even immediately before LF, is file content.
    parts = before.split(b"\n")
    src = [s+b"\n" for s in parts[:-1]]
    if parts[-1]:
        src.append(parts[-1])
    out, pos = [], 0
    while rows:
        h = HUNK.fullmatch(rows.popleft())
        if not h:
            raise ValueError("bad hunk header")
        i, n, j, m = map(int, h.groups(b"1"))
        # Nonempty ranges count from 1, empty ones specify a gap.
        i -= int(n != 0)
        j -= int(m != 0)
        if not pos <= i <= len(src)-n or len(out)+i-pos != j:
            raise ValueError("bad hunk offset")
        out.extend(src[pos:i])
        pos = i
        while rows and not rows[0].startswith(b"@@"):
            row = rows.popleft()
            if row[:1] not in (b" ", b"-", b"+"):
                raise ValueError("bad hunk line")
            value = row[1:]+b"\n"
            if rows and rows[0] == NO_LF:
                rows.popleft()
                value = value[:-1]
            if row[:1] != b"+":
                if pos >= len(src) or src[pos] != value:
                    raise ValueError("old content mismatch")
                pos += 1
            if row[:1] != b"-":
                out.append(value)
        if pos != i+n or len(out) != j+m:
            raise ValueError("bad hunk counts")
    out.extend(src[pos:])
    if any(not s.endswith(b"\n") for s in out[:-1]) or (out and not out[-1]):
        raise ValueError("misplaced missing-LF marker")
    return b"".join(out)


def control(files: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    (old, before), (new, after) = files
    if old == new or len(before)+len(after) > 1 << 20:
        raise ValueError("expected two distinct paths and at most 1 MiB")
    for path, data in files:
        if (not re.fullmatch(r"[a-zA-Z0-9_./-]{1,4096}", path) or path == "-"
                or any(p in ("", ".", "..") for p in path.split("/"))):
            raise ValueError("expected simple relative ASCII paths")
        if not isinstance(data, bytes) or b"\0" in data or data.count(b"\n") > 16384:
            raise ValueError("expected small text files")
        data.decode("utf-8")
    with TemporaryDirectory() as tmp:
        (Path(tmp)/"a").write_bytes(before)
        (Path(tmp)/"b").write_bytes(after)
        proc = subprocess.run(["diff", "-u", "--label", old, "--label", new, "--", "a", "b"],
                              cwd=tmp, env={"LC_ALL": "C"}, capture_output=True, timeout=10)
    if proc.stderr or proc.returncode != int(before != after):
        raise ValueError(f"diff failed ({proc.returncode}): {proc.stderr[:200]!r}")
    if restore(before, proc.stdout, old, new) != after:
        raise ValueError("unified diff failed round trip")
    return [(f"cat -- {old}", before), (f"diff -u -- {old} {new}", proc.stdout)]
