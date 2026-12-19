"""Bounds at direct in-module calls, conditional on successful argument evaluation."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from intervals01 import MAX
from syntax01 import Node
from impact.why.explain import TraceCompiler, report


def calls(body):
    """Match the ordinary Nova call syntax, including calls inside arguments."""
    todo = [body]
    while todo:
        node = todo.pop()
        if isinstance(node, Node):
            if node.op == "call" and node.args[0].op == "id":
                yield node.args[0].args[0], node
            todo.append(node.args)
        elif isinstance(node, (tuple, list)):
            todo.extend(reversed(node))


def sites(c, name):
    if set(c.fns) != set(c.trace):
        raise ValueError("whole library required")
    if name not in c.fns or list(c.fns[name][1].values()) != ["usize"]:
        raise ValueError("expected one plain usize argument")
    for caller, (_, _, _, body) in c.fns.items():
        facts = c.trace[caller].intervals
        for target, node in calls(body):
            if target == name:
                (arg,) = node.args[1]
                interval = facts.get(id(arg))
                if interval is not None and not 0 <= interval[0] <= interval[1] <= MAX:
                    interval = None
                yield dict(caller=caller, at=node.pos, bounds=interval)


def scope(c, name, *, closed=False):
    """The upper bound need not be attained. Never infer a closed library."""
    if type(closed) is not bool:
        raise ValueError("closed must be a boolean")
    rows = list(sites(c, name))
    hi = None
    maxima = []
    suggestions = []
    if not rows:
        status = "unused"
    elif any(r["bounds"] is None for r in rows):
        status = "unknown"
    else:
        hi = max(r["bounds"][1] for r in rows)
        maxima = sorted({r["caller"] for r in rows if r["bounds"][1] == hi})
        status = "wide" if hi == MAX else "bounded"
        if closed and hi < MAX:
            info = report(c, name, hi=hi)
            for item in info.get("scope", {}).get("projections", []):
                d = item["divisor"]
                if item["quotient_max"] < MAX // d:
                    suggestions.append(
                        dict(at=item["at"], divisor=d, modulus=item["quotient_max"] + 1)
                    )
    return dict(
        function=name,
        bits=64,
        closed=closed,
        status=status,
        sites=rows,
        internal_hi=hi,
        upper_callers=maxima,
        projections=suggestions,
    )


def compact(result):
    n = len(result["sites"])
    header = f"{result['function']} usize64, мест вызова {n}."
    hi = result["internal_hi"]
    if hi is None:
        return header + (" Нет вызовов в модуле." if n == 0 else " Граница неизвестна.")
    if hi == MAX:
        return header + " Сузить диапазон по модулю не удалось."
    callers = ", ".join(result["upper_callers"])
    text = f"{header} В модуле аргумент ≤{hi} (оценка по {callers})."
    if not result["closed"]:
        return text + " Внешние вызовы не учтены."
    if result["projections"]:
        text += " Следующее верно, только если других вызовов нет."
    for p in result["projections"]:
        text += f" В {p['at']} после / {p['divisor']} допустим % {p['modulus']}."
    return text


def analyze(text, name, *, closed=False):
    c = TraceCompiler(text)
    c.build(True)
    return scope(c, name, closed=closed)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("function")
    p.add_argument(
        "--closed",
        action="store_true",
        help="assert no additional calls, including from outside Nova",
    )
    p.add_argument("--brief", action="store_true")
    args = p.parse_args()
    try:
        info = analyze(args.source.read_text(), args.function, closed=args.closed)
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    print(compact(info) if args.brief else json.dumps(info, ensure_ascii=False, indent=2))
