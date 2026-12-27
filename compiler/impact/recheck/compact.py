"""Optional compact rendering next to the caller's request, including every check."""
from collections import deque

from impact.batch.review import brief
from syntax01 import Parser


def definitions(text, wanted):
    """Selected definitions of a checked scalar module. Omit comments, keep token gaps."""
    rows = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    items = Parser(text).items
    found = {}
    name, depth = None, 0
    for i, (token, pos) in enumerate(items):
        if token == "fn":
            name = items[i+1][0]
            line, col = map(int, pos.split(":"))
            parts = []
        if name is None:
            continue
        if name in wanted and token != "\n":
            y, x = map(int, pos.split(":"))
            if y != line:
                parts.append("\n" * (y - line))
                col = 1
            parts.extend((rows[y-1][col-1:x-1], token))
            line, col = y, x + len(token)
        depth += (token == "{") - (token == "}")
        if token == "}" and not depth:
            if name in wanted:
                found[name] = "".join(parts)
            name = None
    return found


def context(raw, graphs, roots, count=8, size=4096):
    """Breadth first, keeping the two graphs separate. Only show whole definitions."""
    queue = deque((side, name) for name in roots for side in range(2))
    seen, order = set(), {}
    while queue:
        side, name = queue.popleft()
        if (side, name) in seen:
            continue
        seen.add((side, name))
        order[name] = None
        queue.extend((side, child) for child in sorted(graphs[side][name]))
    names = list(order)[:count]
    before, after = [definitions(data.decode("utf-8"), set(names)) for data in raw]
    blocks = []
    remaining = size
    for name in names:
        old, new = before.get(name), after.get(name)
        if old is not None and old == new:
            block = "общий текст " + new
        else:
            block = "было " + (old or "отсутствует") + "\nсейчас " + (new or "отсутствует")
        width = len(block.encode("utf-8")) + int(bool(blocks))
        if width <= remaining:
            blocks.append(block)
            remaining -= width
    return dict(text="\n".join(blocks), omitted=len(order)-len(blocks))


def source_lines(part):
    if part["text"]:
        yield part["text"]
    if part["omitted"]:
        yield f"пропущено определений из-за лимита {part['omitted']}"


def render(result, paths=False):
    if result["status"] == "source":
        return "\n".join(source_lines(result["related"]))
    if result["status"] == "plan":
        return "\n".join(" ".join((name, row["action"], " → ".join(row.get("path", ())))).rstrip()
                         for name, row in result["entries"].items())
    if "checks" not in result:
        return "неизвестно " + result["reason"]
    lines = brief(dict(result, target="проверок")).splitlines()
    lines[0] = f"Всего проверок {len(result['checks'])}, итог " + lines[0].split()[-1]
    repeated = len(result["checks"]) - len(result["reused"])
    lines.append(f"повторено {repeated}, использовано прежних {len(result['reused'])}")
    if paths:
        for check in result["checks"]:
            if check["status"] != "violation":
                continue
            entry = check["entry"]
            path = result["plan"]["entries"][entry].get("path")
            if path:
                lines.append("ближайшая правка по вызовам " + " → ".join(path))
    if "related" in result:
        lines.extend(source_lines(result["related"]))
    return "\n".join(lines)
