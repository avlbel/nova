"""Cross-check opt-in chains against the older 19-pair corpus and independent oracle."""
import argparse
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import read
from impact.guards.study import DOMAIN
from impact.returns import cases
from impact.reuse import cases as negative
from impact.reuse.plan import analyze
from impact.transfer.study import verify_file
from impact.witness.study import invoke, pair, write_sources


def series():
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        for name in sorted(negative.NEGATIVE):
            paths, _ = write_sources(folder, negative.sources(name))
            r, _ = invoke([*paths, "--chains", "--run"], enc)
            assert r["status"] == "unknown"
        for name in cases.PRIOR + cases.EXTRA:
            src = cases.sources(name)
            paths, data = write_sources(folder, src)
            opts = [*paths, "--entry", src[2], "--target", src[3]]
            base, _ = invoke(opts, enc)
            supported = base["status"] == "planned"
            assert supported == (not analyze(*src).reason)
            truth = {x: tuple(cases.reference(name, x, rev)[1] for rev in (0, 1)) for x in DOMAIN}
            changed = {x for x, (v, w) in truth.items() if v != w}
            for method in ("direct", "packed", "split"):
                compact, detail, tokens, verbose = pair([*opts, "--chains", "--method", method, "--run"], enc)
                assert compact["status"] in ("inconclusive", "difference")
                assert (compact.get("path") == "chain") == (not supported)
                xs = compact["probes"]
                assert sum(compact["batches"]) == len(detail["answers"]) <= 64
                if not supported:
                    assert len(compact["batches"]) <= 1
                for a, pair_values in detail["answers"].items():
                    assert pair_values == [str(cases.reference(name, int(a), rev)[0]) for rev in (0, 1)]
                for item in detail["inputs"]:
                    x = item["x"]
                    arg = cases.reference(name, x, 0)[2]
                    possible = [x, x//2] if name == "double" else [] if arg is None else [arg]
                    assert item["possible"] == list(map(str, possible)), (name, x)
                    assert item["observed"] == list(map(str, truth[x])), (name, x)
                    if item["prediction"] is not None:
                        assert item["prediction"] == item["observed"]
                first = next((x for x in xs if x in changed), None)
                assert compact.get("x") == first
                assert (compact["status"] == "difference") == (first is not None)
                assert [p.read_bytes() for p in paths] == data
                yield dict(name=name, method=method, base=int(supported), observed=len(changed),
                           queries=sum(compact["batches"]), probes=" ".join(map(str, xs)),
                           status=compact["status"], x="" if first is None else first,
                           compact=tokens, verbose=verbose)


def report(rows):
    for method in ("direct", "packed", "split"):
        sel = [r for r in rows if r["method"] == method]
        print(method, len(sel), "baseline", sum(int(r["base"]) for r in sel),
              "changes", sum(bool(int(r["observed"])) for r in sel),
              "found", sum(r["status"] == "difference" for r in sel),
              "max tokens", max(int(r["compact"]) for r in sel))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument("--out", type=Path)
    opts.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = args.out or HERE
    if args.out or args.verify:
        if not __debug__:
            parser.error("verification needs Python assertions")
        rows = list(series())
        assert len(rows) == 19*3
        if args.out:
            root.mkdir()
        verify_file(root, "chains.csv", rows, bool(args.out))
    report(read(root/"chains.csv"))
