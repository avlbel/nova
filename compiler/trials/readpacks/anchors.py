"""Align two LF-terminated texts using ordered unique lines and exact gap edges."""
from bisect import bisect_left
from collections import Counter


def _anchors(left, right):
    """Longest strictly increasing subsequence of second-file positions."""
    a, b = Counter(left), Counter(right)
    lookup = {line:j for j, line in enumerate(right) if b[line] == 1}
    ends, paths = [], []
    for i, line in enumerate(left):
        if a[line] != 1 or line not in lookup:
            continue
        j = lookup[line]
        k = bisect_left(ends, j)
        path = (i, j, paths[k-1] if k else None)
        if k == len(ends):
            ends.append(j)
            paths.append(path)
        else:
            ends[k], paths[k] = j, path
    matches = []
    current = paths[-1] if paths else None
    while current is not None:
        i, j, current = current
        matches.append((i, j))
    return reversed(matches)


def _trim(a, b):
    start = end = 0
    size = min(len(a), len(b))
    while start < size and a[start] == b[start]:
        start += 1
    while end < size-start and a[-1-end] == b[-1-end]:
        end += 1
    return start, end


def blocks(left, right):
    """Construct a possible reply. The reader checks price, line cap and byte equality."""
    if any(not s.endswith("\n") or s.startswith("@") or "\n@" in s for s in (left, right)):
        return None
    out = []
    previous = None

    def emit(label, lines):
        nonlocal previous
        if lines:
            if previous != label:
                out.append("@"+label)
            out.extend(lines)
            previous = label

    a, b = left[:-1].split("\n"), right[:-1].split("\n")
    head, tail = _trim(a, b)
    emit("*", a[:head])
    suffix = a[len(a)-tail:]
    a, b = a[head:len(a)-tail], b[head:len(b)-tail]
    x = y = 0
    for i, j in [*_anchors(a, b), (len(a), len(b))]:
        gap_a, gap_b = a[x:i], b[y:j]
        start, end = _trim(gap_a, gap_b)
        emit("*", gap_a[:start])
        emit("a", gap_a[start:len(gap_a)-end])
        emit("b", gap_b[start:len(gap_b)-end])
        emit("*", gap_a[len(gap_a)-end:])
        if i < len(a):
            emit("*", [a[i]])
        x, y = i+1, j+1
    emit("*", suffix)
    return "\n".join(out)+"\n"
