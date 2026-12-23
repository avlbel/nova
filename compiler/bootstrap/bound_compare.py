"""B4 extension. Check the transferred tables, owned memory and syntax positions."""

from argparse import ArgumentParser
from collections import Counter
import gc
from importlib.util import module_from_spec, spec_from_file_location
from itertools import chain
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import bind_check
from bind_ref import Reference, Outside
import bind_samples
import host
import program_check
import tree_compare
import tree_host
import verify as v


def compare(folder, count, schedule):
    spec = spec_from_file_location("tree_adapter", folder / "tree_adapter.py")
    mod = module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.BINDINGS and mod.SCHEDULE == schedule
    extra = ()
    if schedule:
        import order_check
        import order_ref

        extra = chain(
            [order_check.program(), "".join(f"struct T{i}{{}}" for i in range(4096))],
            order_ref.tricky(),
            order_ref.exhaustive(),
            order_ref.generated(count, 2459),
        )
    stats = Counter()
    saved = []
    items = chain(
        extra,
        [bind_check.program(), program_check.program()],
        (s for _, s in v.corpus()),
        bind_samples.directed(),
        program_check.examples(),
        program_check.fuzz(count, 2431),
        tree_compare.quoted(count),
        bind_samples.generated(count, 2423),
    )
    for j, s in enumerate(items):
        try:
            expected = Reference(s)
        except Outside:
            error = tree_compare.result(mod.Parser, s)
            assert error[0] == "E_B4" and error[1] in {
                pos for t, pos in v.Parser(s).items if t == "let"
            }
            stats["outside"] += 1
        except v.Error:
            want = tree_compare.result(v.Parser, s)
            assert tree_compare.result(mod.Parser, s) == want
            step, sites, *output = mod._native.parse(s)
            assert step[0] and 0 < len(sites) <= 2 and not any(output)
            stats[want[0]] += 1
        else:
            result = mod.Parser(s).parse()
            assert result.functions == expected.tree.functions
            assert result.records == expected.tree.records
            assert result.entities == expected.tree.entities
            if schedule:
                p = order_ref.Schedule(s)
                assert result.events == [(kind, p.items[i][0]) for kind, i in p.events]
            links = result.bindings.links
            assert links.readonly and links.tolist() == expected.targets
            if j < 10 or j % 500 == 0:
                saved.append((links, expected.targets))
            stats["ok"] += 1
    for n in (256, 65536, 262144):
        step, sites, *output = mod._native.parse("@" + "!" * n)
        assert step == (1, 1, 0, 0) and set(sites) == {1} and not any(output)
    deep = mod.Parser(bind_samples.deep(16384)).parse()
    assert sum(bool(i) for i in deep.bindings.links) == 8
    for bad, exc in ((b"x", TypeError), ("\udfff", UnicodeError)):
        try:
            mod._native.parse(bad)
        except exc:
            pass
        else:
            raise AssertionError("accepted invalid source")
    gc.collect()
    for links, expected in saved:
        assert links.tolist() == expected
    print(sum(stats.values()), dict(stats), "retained", len(saved), flush=True)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--random", type=int, default=2000)
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--child", type=Path)
    opt.add_argument("--cc", choices=("gcc", "clang"))
    opt.add_argument("--schedule", action="store_true")
    args = opt.parse_args()
    if args.child:
        compare(args.child, args.random, args.schedule)
        return
    with tempfile.TemporaryDirectory() as work:
        for cc in [args.cc] if args.cc else ["gcc", "clang"]:
            folder = Path(work) / cc
            tree_host.build(
                folder, cc, args.sanitize, bindings=True, schedule=args.schedule
            )
            env = host.instrument(cc) if args.sanitize else None
            sp.run(
                [
                    sys.executable,
                    "-S",
                    __file__,
                    *(["--schedule"] if args.schedule else []),
                    "--child",
                    str(folder),
                    "--random",
                    str(args.random),
                ],
                env=env,
                check=True,
            )
            print(cc, "ok", flush=True)


if __name__ == "__main__":
    main()
