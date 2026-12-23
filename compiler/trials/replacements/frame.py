"""Candidate protocol for the scalar exercise only. An @ line is always control."""

import re
from desk import edit

RULE = (
    "Верни замены по возрастанию без пересечений. Заголовок @L,D на отдельной строке, "
    "затем новые строки. С L-й строки исходника (от 1) удали D строк и вставь новые. "
    "В конце всего ответа отдельная строка @end."
)
HEADER = re.compile(r"@([1-9][0-9]*),([0-9]+)\n")


def lines(s):
    # The counted implementation uses splitlines. Never mix LF with any
    # separator that could split one displayed line into multiple addresses.
    parts = s.splitlines(keepends=True)
    if "\r" in s or any(not p.endswith("\n") for p in parts):
        raise ValueError("expected LF lines")
    return parts


def counted(message):
    parts = lines(message)
    if not parts or parts[-1] != "@end\n":
        raise ValueError("missing @end")
    out = []
    i = 0
    while i < len(parts) - 1:
        header = parts[i]
        if not HEADER.fullmatch(header):
            raise ValueError("expected @L,D")
        i += 1
        start = i
        while not parts[i].startswith("@"):
            i += 1
        out.append(f"{header[:-1]},{i - start}\n")
        out.extend(parts[start:i])
    if not out:
        raise ValueError("no edits")
    return "".join(out)


def apply(snapshot, current, message):
    if snapshot != current:
        raise ValueError("stale source")
    lines(snapshot)
    return edit.apply(snapshot, current, counted(message))
