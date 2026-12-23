"""Count whole functions and expression forms on the actual library."""

from collections import Counter
import bind_ref
import local_check
import local_ref
import subset


def count(source):
    ref = bind_ref.Reference(source)
    table = local_ref.Expected(source)
    assert not table.status
    rows = dict(
        zip([ref.items[h[0]][0] for h in ref.tree.heads], table.rows, strict=True)
    )
    print(
        "tokens",
        len(ref.items),
        "functions",
        len(ref.tree.functions),
        "records",
        len(ref.tree.records),
    )
    exprs = Counter()
    shapes = Counter()
    for name, (_, _, _, body) in ref.tree.functions.items():
        missing = set()
        for s in subset.nodes(body):
            if s.op in ("let", "var", "return", "if"):
                expr = s.args[2] if s.op in ("var", "let") else s.args[0]
                simple = (
                    expr is None
                    or expr.op in ("literal", "id")
                    or (expr.op == "field" and expr.args[0].op == "id")
                )
                exprs[s.op, "simple" if simple else expr.op] += 1
            if s.op not in ("let", "var", "return", "if", "literal", "id", "field"):
                missing.add(s.op)
        shapes[rows[name][0]] += 1
        if len(missing) <= 1:
            print("shape", name, *sorted(missing))
    print("kinds", dict(shapes))
    for k in ("let", "var", "if", "return"):
        print(k, {op: n for (a, op), n in sorted(exprs.items()) if a == k})


if __name__ == "__main__":
    count(local_check.program())
