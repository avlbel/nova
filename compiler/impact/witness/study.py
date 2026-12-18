"""Verify the reviewer as a separate CLI process on complete input files."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import read
from impact.direct.study import orders
from impact.guards.study import DOMAIN
from impact.reuse import cases as prior
from impact.reuse.plan import analyze
from impact.staged.study import corpus
from impact.transfer.study import verify_file
from impact.witness.examples import NAMES


def invoke(params, enc):
    p = subprocess.run([sys.executable, str(HERE/"probe.py"), *params], capture_output=True,
                       text=True, timeout=90)
    value = json.loads(p.stdout)
    assert p.stderr == "" and p.returncode == dict(unknown=2, planned=0, inconclusive=1,
                                                 difference=0)[value["status"]], (params, p)
    return value, len(enc.encode(p.stdout.rstrip("\n")))


def pair(params, enc):
    normal, tokens = invoke(params, enc)
    verbose, more = invoke([*params, "--details"], enc)
    extra = verbose.pop("detail", None)
    assert normal == verbose, params
    return normal, extra, tokens, more


def controls(enc):
    results = {}
    for name in NAMES:
        args = ["--example", name, "--run"]
        if name == "renamed":
            args += ["--entry", "total", "--target", "fee"]
        r, _, tokens, _ = pair(args, enc)
        if name in ("dependent", "bounded", "bad", "changed"):
            assert r["status"] == "unknown"
        elif name in ("late", "cancel", "renamed", "unreachable", "middle"):
            assert r["status"] == "inconclusive", (name, r)
        else:
            assert r["status"] == "difference", (name, r)
        results[name] = dict(compact=tokens, output=r)
    return results


def write_sources(folder, src):
    paths = [folder/"before.nova", folder/"after.nova"]
    data = [s.encode() for s in src[:2]]
    for path, content in zip(paths, data):
        path.write_bytes(content)
    return paths, data


def generate():
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    saved = {(r["group"], r["name"], r["method"]): r
             for r in read(HERE.parent/"staged"/"matrix.csv") if r["cap"] == "64"}
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        for name in sorted(prior.NEGATIVE):
            paths, _ = write_sources(folder, prior.sources(name))
            r, _ = invoke([*paths, "--run"], enc)
            assert r["status"] == "unknown"
        for i, (group, name, src, reference) in enumerate(corpus(), 1):
            paths, data = write_sources(folder, src)
            hashes = [sha256(s).hexdigest() for s in data]
            direct = orders(analyze(*src))["spread"][:3]
            plan, planned_tokens = invoke(paths, enc)
            assert plan["status"] == "planned" and plan["probes"] == direct
            assert plan["sources"] == hashes
            truth = {x: tuple(reference(x, rev)[1] for rev in (0, 1)) for x in DOMAIN}
            changed = {x for x, (v, w) in truth.items() if v != w}
            for method in ("direct", "packed", "split"):
                args = [*paths, "--run", "--method", method]
                compact, detail, tokens, verbose = pair(args, enc)
                assert compact["sources"] == hashes and compact["method"] == method
                if method == "direct":
                    xs = direct
                    assert not detail["orders"] and not detail["answers"]
                else:
                    frozen = saved[group, name, method]
                    xs = list(map(int, frozen["xs"].split()))
                    assert " ".join(x for batch in detail["orders"] for x in batch) == frozen["arguments"]
                    assert len(detail["orders"][0]) == int(frozen["first"])
                    assert len(detail["orders"]) == int(frozen["batches"])
                    assert len(detail["answers"]) == 64
                    for a, values in detail["answers"].items():
                        assert values == [str(reference(int(a), rev)[0]) for rev in (0, 1)]
                assert compact["batches"] == list(map(len, detail["orders"]))
                assert compact["probes"] == xs and [r["x"] for r in detail["inputs"]] == xs
                for item in detail["inputs"]:
                    x = item["x"]
                    assert item["observed"] == list(map(str, truth[x]))
                    assert item["possible"] == list(map(str, reference(x, 0)[2]))
                    if item["prediction"] is not None:
                        assert item["observed"] == item["prediction"]
                first = next((x for x in xs if x in changed), None)
                if first is not None:
                    assert compact["status"] == "difference" and compact["x"] == first
                    assert (compact["before"], compact["after"]) == tuple(map(str, truth[first]))
                else:
                    assert compact["status"] == "inconclusive"
                assert [path.read_bytes() for path in paths] == data
                yield dict(group=group, name=name, method=method, observed=len(changed),
                           status=compact["status"], x="" if first is None else first,
                           queries=sum(compact["batches"]), probes=" ".join(map(str, xs)),
                           planned=planned_tokens, compact=tokens, verbose=verbose)
            if i % 8 == 0:
                print(f"checked {i} pairs", file=sys.stderr, flush=True)


def report(rows, examples):
    for method in ("direct", "packed", "split"):
        sel = [r for r in rows if r["method"] == method]
        print(method, len(sel), "changes", sum(bool(int(r["observed"])) for r in sel),
              "found", sum(r["status"] == "difference" for r in sel))
        for key in ("planned", "compact", "verbose"):
            counts = [int(r[key]) for r in sel]
            print(key, "min", min(counts), "median", median(counts), "max", max(counts))
    print("extra controls", len(examples), "max", max(r["compact"] for r in examples.values()))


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
        import tiktoken
        examples = controls(tiktoken.get_encoding("o200k_base"))
        rows = list(generate())
        assert len(rows) == 62*3
        if args.out:
            root.mkdir()
            (root/"controls.json").write_text(json.dumps(examples, indent=2)+"\n")
        verify_file(root, "matrix.csv", rows, bool(args.out))
        assert json.loads((root/"controls.json").read_text()) == examples
    report(read(root/"matrix.csv"), json.loads((root/"controls.json").read_text()))
