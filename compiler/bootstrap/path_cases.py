"""Label forks by enumerating complete histories, including one ignoring returns."""

from collections import Counter
from itertools import product
import json
from pathlib import Path

import loan_cases as loans

full = loans.base.flow.straight.full
HERE = Path(__file__).parent
OWNERS = {"M": "v", "N": "w"}
READS = {"R": "r", "Q": "q", "T": "t", "X": "r", "Y": "t"}
RETURNS = "ZAXY"
HEAD = "fn f(z:&i32,a:&i32,flag:bool)->&i32{\nlet v=Array<i32>()\nlet w=Array<i32>()\n"
NAMES = {"r": "v", "q": "v", "t": "w"}


def frozen():
    rows = (HERE / "loan-branches.jsonl").read_text().splitlines()
    assert len(rows) == 32
    for line in rows:
        item = json.loads(line)
        text, expect = item["source"], item["expect"]
        answer = full(text)
        assert json.loads(json.dumps(answer)) == expect
        yield "frozen", text, None if item["id"] == "invalid-shadow" else answer


def label(tree, test="flag", ty="i32"):
    """Build text and all paths before considering which statements return."""
    lines = HEAD.replace("i32", ty).splitlines()
    lines.extend(["let r=&v[0]", "let q=r", "let t=&w[1]"])
    steps = {}
    uses = {}

    def visit(items):
        choices = [[]]
        for item in items:
            idx = len(lines) + 1
            if isinstance(item, tuple):
                yes, no = item
                lines.append(f"if {test}{{")
                steps[idx] = "?"
                left = visit(yes)
                lines.append("}else{")
                right = visit(no)
                lines.append("}")
                choices = [
                    prefix + [idx] + arm for prefix in choices for arm in left + right
                ]
            else:
                steps[idx] = item
                if item in RETURNS:
                    name = READS.get(item, item.lower())
                    prefix = "return "
                else:
                    name = OWNERS[item] if item in OWNERS else READS[item]
                    prefix = f"let copy{idx}="
                lines.append(prefix + name)
                uses[idx] = f"{idx}:{len(prefix) + 1}"
                for path in choices:
                    path.append(idx)
        return choices

    paths = visit(tree)
    source = "\n".join(lines) + "\n}"
    # A segmented suffix may cite a read that is dead after an early return.
    # Enumerating without terminating at returns gives the diagnostic order.
    later = {i: set() for i in steps}
    live = {i: set() for i in steps}
    reached = set()
    for path in paths:
        end = next(
            (k + 1 for k, i in enumerate(path) if steps[i] in RETURNS), len(path)
        )
        reached.update(path[:end])
        for k, i in enumerate(path):
            later[i].update(path[k + 1 :])
            if k < end:
                live[i].update(path[k + 1 : end])
    sources = set()
    for i, op in steps.items():
        if i not in reached:
            return source, ("E_TYPE", f"{i}:1", "unreachable statement", ())
        if op in OWNERS:
            sites = [uses[k] for k, old in steps.items() if old == op and i in live[k]]
            if sites:
                return source, loans.base.moved(OWNERS[op], uses[i], *sites)
            for line, (ref, owner) in enumerate(NAMES.items(), 4):
                if owner != OWNERS[op]:
                    continue
                if any(READS.get(steps[k]) == ref for k in live[i]):
                    first = min(k for k in later[i] if READS.get(steps[k]) == ref)
                    return source, loans.conflict(
                        uses[i], ref, ref != "q", f"{line}:7", uses[first]
                    )
        elif op in "XY":
            return source, ("E_ESCAPE", f"{i}:1", "reference escapes local storage", ())
        elif op in "ZA":
            sources.add(op.lower())
    if not all(any(steps[k] in RETURNS for k in path) for path in paths):
        return source, ("E_TYPE", "1:1", "missing return", ())
    return source, ("ok", tuple(sorted(sources)))


def matrix():
    leaves = ("", "M", "N", "R", "Q", "T", "MZ", "MA", "MR", "MQ", "NZ", "Z", "X", "ZR")
    for left, right, tail in product(
        leaves, leaves, ("", "Z", "X", "MZ", "RZ", "QZ", "NTZ", "QRZ")
    ):
        if not {"M", "N"}.intersection(left + right + tail):
            continue
        for cond, ty in (("flag", "i32"), ("false", "bool")):
            yield "fork", *label([(left, right), *tail], test=cond, ty=ty)
    for a, b, c, d in product(("", "M", "R", "Z", "MZ", "Q"), repeat=4):
        yield "nested", *label(["M", ([(a, b)], [(c, d)]), "R", "Z"])
        yield "successive", *label([(a, b), "N", (c, d), "Q", "T", "A"])


def extra():
    head = HEAD + "let r=&v[0]\n"
    moved = loans.base.moved
    conflict = loans.conflict
    ok = ("ok", ("z",))
    for body, answer in (
        ("if flag{let b=v}\nlet q=&v[0]\nreturn z", moved("v", "6:8", "5:15")),
        ("if flag{let b=v}\nv.push(true)\nreturn z", moved("v", "6:1", "5:15")),
        (
            "if flag{let b=v}\nv.push(true)\nreturn r",
            conflict("5:15", "r", True, "4:7", "7:8"),
        ),
        (
            "v.push(1)\nif flag{let b=v}\nreturn r",
            ("E_MUT", "5:1", "immutable destination", ()),
        ),
        ("if 1{let b=v}\nreturn r", ("E_TYPE", "5:4", "expected bool, got i32", ())),
        (
            "if flag{let b=v\nlet s=&b[0]\nlet c=b\nreturn s}\nreturn z",
            conflict("7:7", "s", True, "6:7", "8:8"),
        ),
        ("if flag{let b=v\nlet c=b\nlet d=b}\nreturn z", moved("b", "7:7", "6:7")),
        ("if flag{let b=v\nreturn z}\nlet b=w\nlet s=r\nreturn z", ok),
        ("if flag{let s=&w[0]\nlet b=w}\nlet s=z\nreturn s", ok),
        ("if flag{let b=v\nreturn z}\nlet b=v\nreturn z", ok),
        (
            "if flag{let b=v\nreturn z}\nlet b=v\nreturn r",
            conflict("7:7", "r", True, "4:7", "8:8"),
        ),
        ("if flag{let b=v\nreturn z}\nlet s=r\nreturn z", ok),
        ("if flag{let b=v}\nlet x=&mut w[0]\nreturn r", None),
        ("if flag{let b=v}\nlet x=missing\nreturn r", None),
        ("if flag{let r=z}\nlet b=v\nreturn r", None),
        ("if flag{let b=v}\nwhile flag{}\nreturn r", None),
        ("if flag{let b=v}\ng()\nreturn r", None),
        ("if flag{let b=v}\nlet x:i32=1\nreturn r", None),
    ):
        yield "extra", head + body + "}", answer


def expected():
    rows = [*frozen(), *matrix(), *extra()]
    answers = Counter()
    groups = Counter()
    seen = set()
    for group, text, answer in rows:
        groups[group] += 1
        assert text not in seen, (group, text)
        seen.add(text)
        if answer:
            actual = full(text)
            assert actual == answer, (group, text, answer, actual)
            answers[answer[0]] += 1
        else:
            answers["outside"] += 1
    print("sources", len(rows), dict(groups), flush=True)
    print("answers", dict(sorted(answers.items())), flush=True)
    return rows


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    expected()
