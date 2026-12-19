"""Verify the published machine code and compare instructions over all widths."""
import argparse
from difflib import unified_diff
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.goose.assembly import normalized
from versus_c.wide.measure import W, WIDE, BOUND, base, compile_one, directory, identify, verify_backend


def check(folder, tools, show, bound, clang):
    root = directory(bound, clang)
    verify_backend(clang)
    series = BOUND if bound else WIDE
    identify(tools)
    saved = {(int(r["task"]), r["mode"], r["symbol"]): r for r in base.read(root/"symbols.csv")}
    for w in W:
        bodies = {}
        for m in series.modes:
            exe, _ = compile_one(folder, w, m, tools, False)
            for row in base.symbols(exe, str(w), m, ("fn_report",)):
                name = row["symbol"]
                assert saved.pop((w, m, name)) == {k: str(v) for k, v in row.items()}, (w, m, name)
                ops = normalized(exe, name)
                assert len(ops) == row["instructions"]
                bodies[m, name] = ops
                if show:
                    print(w, m, name, *ops, sep="\n")
        pairs = [("nova", "ir"), ("ir", "bound")] if bound else [
            ("nova", "field"), ("c", "cpp"), ("tag", "tip"), ("manual", "tip")]
        for a, b in pairs:
            names = sorted({s for m, s in bodies if m in (a, b)})
            for name in names:
                left, right = (bodies.get((m, name), []) for m in (a, b))
                print(w, a, b, name, len(left), len(right), "same" if left == right else "different")
                if left != right:
                    print("\n".join(unified_diff(left, right, a, b, lineterm="")))
    assert not saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", type=Path, required=True)
    parser.add_argument("--tip", type=Path, required=True)
    parser.add_argument("--show", action="store_true")
    parser.add_argument("--bound", action="store_true")
    parser.add_argument("--clang", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), dict(tag=args.tag.resolve(), tip=args.tip.resolve()), args.show, args.bound, args.clang)
