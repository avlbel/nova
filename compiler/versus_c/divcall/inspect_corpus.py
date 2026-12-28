"""Audit coverage of the original call-only specialization on the frozen corpus."""
from collections import Counter
from same import corpus, issue
from lower import Compiler, Prepared, nodes
from syntax01 import Parser, Error, Node

def walk(item, loop=None):
    if isinstance(item, (list, tuple)):
        for n in item:
            yield from walk(n, loop)
    elif isinstance(item, Node):
        if item.op == "binary" and item.args[0] == "%":
            yield item.args[2], loop
        if item.op in ("while", "loop"):
            condition, body, _ = item.args
            assert not list(walk(condition))
            yield from walk(body, item)
        else:
            yield from walk(item.args, loop)


def inspect(archives):
    seen = set()
    counts, decisions, shapes = Counter(), Counter(), Counter()
    for path, text in corpus():
        is_package = path.startswith(("reference.json/", "programs.json/"))
        if is_package != archives:
            continue
        counts["files"] += 1
        seen.add(text)
        ordinary = issue(lambda t: Compiler(t, compact=True), text)
        candidate = issue(lambda t: Prepared(t, "d78", compact=True), text)
        instance = candidate[2]
        if archives:
            assert instance and ordinary[2] and instance.copies == 1
            counts["copies"] += 1
            continue
        assert ordinary[:2] == candidate[:2]
        try:
            syntax = Parser(text).parse()
        except Error as e:
            assert not instance and e.code == ordinary[0][0] == "E_SYNTAX"
            counts["parse_error"] += 1
            print(path, e)
            continue
        if instance:
            counts["ok"] += 1
            decisions.update(s["reason"] for s in instance.decisions.values())
            counts["copies"] += instance.copies
        else:
            counts[ordinary[0][0]] += 1
        for name, (_, _, _, body) in syntax.functions.items():
            mods = list(walk(body))
            assert len(mods) == sum(n.op=="binary" and n.args[0]=="%" for n in nodes(body))
            groups = Counter()
            for rhs, loop in mods:
                counts["remainders"] += 1
                shapes[rhs.op, loop is not None] += 1
                if rhs.op == "id" and loop is not None:
                    groups[loop.pos, rhs.args[0]] += 1
            if groups:
                reason = instance.decisions[name]["reason"] if instance else "invalid"
                print(path, name, reason, dict(groups))
                counts["loops_ge2"] += sum(n >= 2 for n in groups.values())
    print("packages" if archives else "files", dict(counts), "unique", len(seen))
    if archives:
        assert (counts["files"], len(seen), counts["copies"]) == (200, 97, 200)
    else:
        print(dict(shapes), dict(decisions))
        assert (counts["files"], len(seen), counts["ok"], counts["copies"]) == (143, 143, 80, 0)
        assert (counts["remainders"], counts["loops_ge2"]) == (197, 9)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    for archives in (False, True):
        inspect(archives)
