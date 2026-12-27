"""Optional compact rendering next to the caller's request, including every check."""
from impact.batch.review import brief


def render(result, paths=True):
    if result["status"] == "plan":
        return "\n".join(f"{name} {row['action']} " + " → ".join(row.get("path", ()))
                         for name, row in result["entries"].items())
    text = brief(dict(result, target="проверок"))
    lines = text.splitlines()
    if "checks" in result:
        lines[0] = f"Всего проверок {len(result['checks'])}, итог " + lines[0].split()[-1]
    if "checks" in result:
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
    return "\n".join(lines)
