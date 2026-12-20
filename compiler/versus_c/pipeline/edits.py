"""A fixed source-exposure policy and compiled negative controls for changed requirements."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from trials.repair.native import invoke
from versus_c.pipeline.inputs import HERE, TASKS, TOP, expected, outputs, pack, probes
from versus_c.pipeline.manual import manual
from versus_c.pipeline.measure import COMPILERS, Kernel, source
from versus_c.pipeline.validate import FNS
from versus_c.residue.kernels import build, digest, traps

LAST = {"clock": 86399, "blend": 65535, "stock": 12285}


def edited(task, bad=False):
    text = source(task)
    if task == "clock":
        text = text.replace("v / 900", "v / 720")
        if bad:
            text = text.replace("v / 60 % 60", "v / 720 % 60")
    elif task == "blend":
        text = text.replace("v * 255", "v * 1023")
        if bad:
            text = text.replace("v * 100 ", "v * 1000 ")
    else:
        assert task == "stock"
        text = text.replace("(v + 23) / 24", "(v + 29) / 30")
        if not bad:
            text = text.replace("(24 - v % 24) % 24", "(30 - v % 30) % 30")
    assert text != source(task)
    return text


def reference(task):
    text = manual(task)
    if task == "clock":
        return text.replace("v / 900", "v / 720")
    if task == "blend":
        return text.replace("v * 255", "v * 1023")
    return text.replace("(v + 23) / 24", "(v + 29) / 30").replace(
        "(24 - v % 24) % 24", "(30 - v % 30) % 30"
    )


def views(task, v, bad=False):
    if task == "clock":
        return v // 720, 100 * (v // 3600) + (v // (720 if bad else 60)) % 60
    if task == "blend":
        return (v * 2046 + 65535) // 131070, (v * (2000 if bad else 200) + 65535) // 131070
    assert task == "stock"
    return -(-v // 30), (-v) % (24 if bad else 30)


def revised(task, rows, bad=False):
    dst = outputs(task, rows)
    n = len(rows)
    if TOP in dst[:n]:
        return dst
    for i, x in enumerate(dst[:n]):
        dst[n + i], dst[2 * n + i] = views(task, x, bad)
    return dst


def all_values(task):
    for v in range(LAST[task] + 1):
        if task == "clock":
            yield (v // 3600, v // 60 % 60, v % 60)
        elif task == "blend":
            yield (v, v, v % 16)
        else:
            yield min(v, 4095), min(4095, max(0, v - 4095)), max(0, v - 8190)


def cases(task):
    rows = list(all_values(task))
    assert all(expected(task, row)[0] == v for v, row in enumerate(rows))
    return rows


def summary(task, tokens):
    names = FNS[task]
    old = source(task)
    texts = [old, edited(task), edited(task, True)]
    result = []
    for text in texts:
        c = Compiler(text)
        c.build(True)
        result.append((c.info, {k: digest(c.done[k].encode()) for k in names}))
    (before, base), (after, real), (wrong, bug) = result

    def functions(src):
        parts = src.split("\n\n")
        return [s + "\n" for s in parts if any(s.startswith("fn " + n + "(") for n in names)]

    left = functions(old)
    right = functions(texts[1])
    assert len(left) == len(right) == 2
    changed = [i for i in range(2) if left[i] != right[i]]
    assert changed == ([0, 1] if task == "stock" else [0])
    rows = cases(task)
    diffs = Counter()
    for v, row in enumerate(rows):
        prev = expected(task, row)[1:]
        valid = views(task, v)
        defect = views(task, v, True)
        for i in (0, 1):
            diffs["change" + str(i)] += prev[i] != valid[i]
            diffs["defect" + str(i)] += valid[i] != defect[i]
    assert diffs["defect0"] == 0 and diffs["defect1"] > 0
    return dict(
        task=task,
        source=[digest(t.encode()) for t in texts],
        manual=digest(reference(task).encode()),
        body=[base, real, bug],
        matches_info=[before == after, after == wrong],
        input=tokens(old),
        read_both=tokens("\n".join(left)),
        read_changed=tokens("\n".join(left[i] for i in changed)),
        write_changed=tokens("\n".join(right[i] for i in changed)),
        checked=len(rows),
        differences=dict(diffs),
    )


def check(sanitize):
    totals = Counter()
    with tempfile.TemporaryDirectory() as work:
        for task in TASKS:
            samples = list(probes(task))
            for bad in (False, True):
                wanted = [(pack(s), revised(task, s, bad)) for s in samples]
                variants = {k: Kernel(edited(task, bad), k) for k in COMPILERS}
                if not bad:
                    variants["c"] = Kernel(reference(task), "c")
                for tool in ("gcc", "clang"):
                    for mode, kernel in variants.items():
                        root = Path(work) / f"{task}_{int(bad)}_{tool}_{mode}"
                        build(root, tool, kernel, sanitize)
                        totals["builds"] += 1
                        for xs, ys in wanted:
                            assert invoke(root / "app", xs)[0] == ys, (task, bad, tool, mode)
                            totals["batches"] += 1
                        if mode != "c":
                            for index, name in enumerate(FNS[task]):
                                scalar = kernel.generate().replace(
                                    "void batch(", "void original_batch("
                                )
                                scalar += (
                                    "\nvoid batch(size_t n,size_t*a,size_t*out){for(size_t i=0;i<n;++i)out[i]=fn_"
                                    + name
                                    + "(a[i]);}\n"
                                )
                                folder = root / ("view" + str(index))
                                build(folder, tool, Kernel(scalar, "view"), sanitize)
                                totals["builds"] += 1
                                if task == "clock":
                                    last = TOP
                                elif task == "blend":
                                    last = (TOP - 32767) // (
                                        1023 if not index else (1000 if bad else 100)
                                    )
                                else:
                                    last = TOP if index else TOP - 29
                                xs = [0, 1, last - 1, last]
                                assert invoke(folder / "app", xs)[0] == [
                                    views(task, x, bad)[index] for x in xs
                                ]
                                if last < TOP:
                                    traps(folder / "app", [last + 1], f"{6 + 4 * index}:13")
                                    totals["stops"] += 1
    print(dict(totals))


def report(verify=False, save=False):
    path = HERE / "edits.json"
    if verify or save:
        from trials.repair.play import token_counter

        tokens = token_counter()
        data = [summary(task, tokens) for task in TASKS]
        if save:
            with path.open("x") as f:
                print(json.dumps(data, indent=2), file=f)
        assert data == json.loads(path.read_text())
    counts = ("input", "read_both", "read_changed", "write_changed")
    for task, item in zip(TASKS, json.loads(path.read_text()), strict=True):
        saved = [item[k] for k in counts]
        assert all(isinstance(v, int) and v > 0 for v in saved)
        # Re-tokenization is optional. Recheck all non-token fields even with -S.
        audit = summary(task, lambda text: None)
        assert audit == {**item, **dict.fromkeys(counts)}
        print(item["task"], saved, item["matches_info"], item["checked"], item["differences"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group()
    for name in ("save", "verify", "check", "sanitize"):
        g.add_argument("--" + name, action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.check or args.sanitize:
        check(args.sanitize)
    else:
        report(args.verify, args.save)
