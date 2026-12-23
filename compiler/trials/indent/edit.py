"""A line replacement protocol tied to the exact source shown in one turn."""

from difflib import SequenceMatcher
import re


def apply(snapshot, current, message):
    if snapshot != current:
        raise ValueError("stale source")
    if not message or not message.endswith("\n") or "\r" in message:
        raise ValueError("incomplete LF message")
    lines = current.splitlines(keepends=True)
    parts = message.splitlines(keepends=True)
    out = []
    cursor = j = 0
    previous = -1
    while j < len(parts):
        m = re.fullmatch(r"@([1-9][0-9]*),([0-9]+),([0-9]+)\n", parts[j])
        if m is None:
            raise ValueError("expected @L,D,N")
        start, remove, insert = map(int, m.groups())
        start -= 1
        j += 1
        if start <= previous or start < cursor or start + remove > len(lines):
            raise ValueError("overlapping or invalid range")
        if remove + insert == 0 or j + insert > len(parts):
            raise ValueError("missing edit")
        out.extend(lines[cursor:start])
        out.extend(parts[j : j + insert])
        j += insert
        cursor, previous = start + remove, start
    return "".join(out + lines[cursor:])


def encode(before, after, single):
    a = before.splitlines(keepends=True)
    b = after.splitlines(keepends=True)
    if a == b:
        raise ValueError("no edits")
    if single:
        lo = hi = 0
        n = min(len(a), len(b))
        while lo < n and a[lo] == b[lo]:
            lo += 1
        while hi < n - lo and a[-hi - 1] == b[-hi - 1]:
            hi += 1
        spans = [(lo, len(a) - hi, lo, len(b) - hi)]
    else:
        ops = SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
        spans = [(i, j, k, end) for op, i, j, k, end in ops if op != "equal"]
    message = "".join(
        f"@{i + 1},{j - i},{end - k}\n" + "".join(b[k:end]) for i, j, k, end in spans
    )
    return message, len(spans)


def controls():
    src = "x\ny\nz\n"
    msg = "@1,1,1\na\n@3,1,0\n@4,0,1\nb\n"
    assert apply(src, src, msg) == "a\ny\nb\n"
    assert apply("", "", "@1,0,1\nx\n") == "x\n"
    for current, body in (
        (src + "q\n", msg),
        (src, ""),
        (src, "@0,1,0\n"),
        (src, "@4,1,0\n"),
        (src, "@1,2,0\n@2,1,0\n"),
        (src, "@3,0,2\nx\n"),
        (src, msg[:-1]),
        (src, "@1,0,0\n"),
        (src, "@2,0,1\na\n@2,0,1\nb\n"),
        (src, "@1,1,0\n?\n"),
    ):
        try:
            apply(src, current, body)
        except ValueError:
            continue
        raise AssertionError((current, body))
