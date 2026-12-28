"""Reversible LF-delimited blocks for two to eight files in request order.

@* addresses every file. Other headers list a nonempty proper subset
in request order. Each block contains at least one source line. A CR
before LF belongs to the source line and is never stripped.
"""


def _names(names):
    try:
        keys = tuple(names)
    except TypeError as exc:
        raise ValueError("expected file names") from exc
    if (not 2 <= len(keys) <= 8 or any(k not in tuple("abcdefgh") for k in keys)
            or len(set(keys)) != len(keys)):
        raise ValueError("expected two to eight distinct names a..h")
    return "".join(keys)


def decode(names, wire: str) -> dict[str, str]:
    """Concatenate each file's blocks. Raise ValueError on malformed input."""
    names = _names(names)
    if not isinstance(wire, str) or not wire.endswith("\n"):
        raise ValueError("missing final LF")
    wire.encode("utf-8")
    files = {k: [] for k in names}
    targets = ""
    empty = False
    for line in wire[:-1].split("\n"):
        if line.startswith("@"):
            if empty:
                raise ValueError("empty block")
            label = line[1:]
            if label == "*":
                targets = names
            elif (0 < len(label) < len(names)
                  and label == "".join(k for k in names if k in label)):
                targets = label
            else:
                raise ValueError("invalid block header")
            empty = True
        else:
            if not targets:
                raise ValueError("content before header")
            for name in targets:
                files[name].append(line)
            empty = False
    if empty or not all(files.values()):
        raise ValueError("empty block or missing file")
    return {k: "\n".join(lines)+"\n" for k, lines in files.items()}


def _rows(files):
    # Align from the top. An insertion can shift the common suffix, so
    # reserve the longest exact shared tail before comparing line numbers.
    columns = {k: text[:-1].split("\n") for k, text in files.items()}
    sizes = {len(lines) for lines in columns.values()}
    tail = 0
    if len(sizes) > 1:
        for row in zip(*(reversed(lines) for lines in columns.values())):
            if len(set(row)) != 1:
                break
            tail += 1
    for i in range(max(sizes)-tail):
        yield {k: lines[i] for k, lines in columns.items() if i < len(lines)-tail}
    for i in range(-tail, 0):
        yield {k: lines[i] for k, lines in columns.items()}


def _layouts(names, row):
    # Keeping files separate can avoid splitting a block for one short
    # common line. Try just these two layouts, not arbitrary partitions.
    groups = {}
    for k, line in row.items():
        groups[line] = groups.get(line, "") + k
    if len(groups) < len(row):
        yield {("*" if keys == names else keys): line for line, keys in groups.items()}
    yield row


def _plan(names, files):
    # States are (UTF-8 bytes so far, layout on this row, previous state).
    # Equal consecutive labels share a header, even if other groups change.
    # At most two states per row and eight files keep the search linear.
    states = [(0, {}, None)]
    for row in _rows(files):
        choices = []
        for layout in _layouts(names, row):
            body = sum(len(line.encode("utf-8"))+1 for line in layout.values())

            def cost(prev):
                return prev[0] + sum(len(k)+2 for k in layout if k not in prev[1])

            best = min(states, key=cost)
            choices.append((cost(best)+body, layout, best))
        states = choices
    plan = []
    _, layout, prev = min(states, key=lambda state: state[0])
    while prev is not None:
        plan.append(layout)
        _, layout, prev = prev
    return reversed(plan)


def _render(plan):
    blocks = []
    active = {}
    for layout in plan:
        current = {}
        for label, line in layout.items():
            if label not in active:
                active[label] = ["@"+label]
                blocks.append(active[label])
            active[label].append(line)
            current[label] = active[label]
        active = current
    return "\n".join(line for block in blocks for line in block)+"\n"


def encode(mapping: dict[str, str]) -> str | None:
    """Return a strictly smaller UTF-8 reply or None to use ordinary read."""
    if not isinstance(mapping, dict):
        return None
    try:
        names = _names(mapping)
        if any(not isinstance(s, str) or not s.endswith("\n") or s.startswith("@")
               or "\n@" in s for s in mapping.values()):
            return None
        plain = "\n".join(k+"\n"+text for k, text in mapping.items())
        limit = len(plain.encode("utf-8"))
    except ValueError:
        return None
    wire = _render(_plan(names, mapping))
    if len(wire.encode("utf-8")) >= limit:
        return None
    if decode(names, wire) != mapping:
        raise AssertionError("block round trip failed")
    return wire
