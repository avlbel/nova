"""D133. Cost of retrieving the complete signed-digit decision for a named function."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).with_suffix(".csv")
COMMAND = "python3 -S nova01.py sample.nova --library --inspect --opt-ir --ir-digits"
FILTERS = {"packed": ".", "function": ".work", "decision": ".work.ir.digits"}


def module(name, n, changed):
    original = (ROOT / "versus_c/llvm01" / (name + ".nova")).read_text()
    prefix, body = original.split("fn work", 1)
    functions = []
    for i in range(n):
        target = i == n // 2
        fn = "work" if target else f"f{i}"
        code = "fn " + fn + body
        if changed and target:
            r = 1048576 if name == "direct" else 2097152
            code = code.replace(f"/ {r}", f"/ {r - 1}", 1)
        functions.append(code)
    return prefix + "\n".join(functions)


def historical(tmp):
    # The D133 byte and token counts refer to the CLI before operands existed.
    sys.path.insert(0, str(ROOT / "versus_c/llvm01"))
    import startup

    rev = "158000d0ab390863869480bed8a3eb7c6ebb5f36"
    return startup.install(tmp, {"d133": startup.files(rev)})["d133", "warm"]


def measure(tmp, match):
    import tiktoken

    enc = tiktoken.get_encoding("o200k_base")
    print(
        "versions",
        tiktoken.__version__,
        enc.name,
        sp.check_output(["jq", "--version"], text=True).strip(),
    )

    def cost(text):
        return len(enc.encode_ordinary(text))

    def digest(text):
        return sha256(text.encode()).hexdigest()

    driver = historical(tmp) if match else ROOT
    for name in ("direct", "close"):
        for n in (1, 4, 16, 64):
            for changed in (0, 1):
                source = module(name, n, changed)
                (tmp / "sample.nova").write_text(source)
                cmd = [sys.executable, "-S", driver / "nova01.py", *COMMAND.split()[3:]]
                run = sp.run(
                    cmd,
                    env={"PATH": ""},
                    cwd=tmp,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=True,
                )
                assert not run.stderr
                full = json.loads(run.stdout)
                assert len(full) == n
                target = full["work"]["ir"]["digits"]
                assert all(
                    row["ir"]["digits"]["applied"] == (key != "work" or not changed)
                    for key, row in full.items()
                )
                if changed:
                    assert (
                        target["applied"] is False and target["reason"] == "same radix"
                    )
                    if match:
                        assert "operands" not in target
                    else:
                        r = 1048576 if name == "direct" else 2097152
                        assert [x[1] for x in target["operands"]] == [r - 1, r, r, r]
                else:
                    assert (
                        target["window_pairs"] == 1024
                        and target["fallback"] == "checked"
                    )
                    assert target["radices"] == (
                        [1048576, 1048576] if name == "direct" else [2097152]
                    )
                    assert target["pair_limit_exclusive"] == min(target["radices"])
                result = dict(
                    name=name,
                    n=n,
                    changed=changed,
                    source=digest(source),
                    output=digest(run.stdout),
                    read=cost("cat sample.nova") + cost(source),
                    command=cost(COMMAND),
                    full=cost(COMMAND) + cost(run.stdout) + cost(run.stderr),
                )
                for key, query in FILTERS.items():
                    p = sp.run(
                        ["jq", "-ce", query],
                        input=run.stdout,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                    assert not p.stderr
                    answer = json.loads(p.stdout)
                    expected = {
                        "packed": full,
                        "function": full["work"],
                        "decision": target,
                    }[key]
                    assert answer == expected
                    result[key] = (
                        cost(COMMAND + " | jq -ce " + query)
                        + cost(p.stdout)
                        + cost(p.stderr)
                        + cost(run.stderr)
                    )
                    if key == "decision":
                        result.update(
                            answer=digest(p.stdout),
                            reply=cost(p.stdout),
                            estimate=cost(COMMAND + " --focus work")
                            + cost(p.stdout)
                            + cost(run.stderr),
                        )
                yield result


def report(rows):
    assert len(rows) == 16
    savings = []
    for left, right in zip(rows[::2], rows[1::2]):
        assert left["name"] == right["name"] and left["n"] == right["n"]
        assert [int(r["changed"]) for r in (left, right)] == [0, 1]
        totals = {
            k: int(left[k]) + int(right[k])
            for k in ("read", "full", *FILTERS, "estimate")
        }
        best = min(totals[k] for k in FILTERS)
        savings.append(1 - totals["estimate"] / best)
        print(
            left["name"],
            left["n"],
            totals,
            "share",
            round(100 * best / totals["packed"], 2),
        )
    print(
        "median estimated saving %",
        round(100 * median(savings), 2),
        "gate",
        median(savings) >= 0.20,
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group()
    group.add_argument("--new", type=Path)
    group.add_argument("--match", action="store_true")
    args = p.parse_args()
    if args.match or args.new:
        with TemporaryDirectory() as work:
            rows = list(measure(Path(work), args.match))
        if args.new:
            with args.new.open("x", newline="") as out:
                w = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
                w.writeheader()
                w.writerows(rows)
        else:
            assert [{k: str(v) for k, v in row.items()} for row in rows] == list(
                csv.DictReader(DATA.open())
            )
            print("matched")
    else:
        rows = list(csv.DictReader(DATA.open()))
    report(rows)
