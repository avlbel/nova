"""Checked modules from two compilers. Only use --kit on trusted submissions."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
from time import perf_counter_ns

from cases import ROOT, TASKS, assignments, compact, contract, digest, initial, read_log, source
from request import respond, SUCCESS
from terminal import report, RULES, CONDITIONS, EXTRA
from impact.audit.verify import Failure, Trap, encoded
from impact.batch.review import Cost, driver, observe
from nova01 import Compiler, Error
from trials.pick import oracle as small
from trials.pick import programs
from trials.weave import oracle as big
from trials.weave import measure
from trials.repair.native import SAN


def expected(m):
    return small.expected("C") if m == "P" else big.expected("B")


def reference(m):
    return small.fixed("C") if m == "P" else big.FIXED["B"]


def program(m, code):
    # Reuse the old array mapping, appending it after the submitted functions.
    text = (programs.source("C", "nova", code) if m == "P" else
            measure.source("B", "nova", ("mixed", code)))
    assert text.startswith(source(m, code))
    return text


def model_digest(model):
    return digest(compact({k: list(map(encoded, v)) for k,v in model.items()}))


def verify_kit(kit):
    checksum = sha256((kit / "SHA256SUMS").read_bytes()).hexdigest()
    sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"],
           check=True, cwd=kit, timeout=30)
    return checksum


def b4(kit, text):
    test = sp.run([kit/"check"], input=text, text=True, capture_output=True, timeout=30)
    emit = sp.run(["bash", kit/"c11.sh", "--diagnostics=json"], input=text, text=True,
                  capture_output=True, timeout=30)
    assert not test.stdout and (test.returncode, test.stderr) == (emit.returncode, emit.stderr)
    assert emit.returncode in (0, 2)
    if emit.returncode:
        assert not emit.stdout and json.loads(emit.stderr)["code"]
        return None
    assert not emit.stderr and emit.stdout
    return emit.stdout


def execute(c, model):
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/"clients"
        flags = SAN if os.getenv("LANE_SANITIZE") else []
        sp.run(["gcc", "-std=c11", "-O2", *flags, "-x", "c", "-", "-o", exe],
               input=c+driver(list(model)), text=True, check=True, timeout=30)
        cost = Cost()
        return {name: observe(exe, i, range(len(values)), cost)
                for i,(name,values) in enumerate(model.items())}


def judge(kit, m, code):
    try:
        text = program(m, code)
    except ValueError:
        return dict(status="format")
    try:
        python = Compiler(text).build(library=True)
    except (Error, RecursionError):
        python = None
    native = b4(kit, text)
    row = dict(source=digest(text))
    if python is None or native is None:
        return dict(row, status="refused", python=python is not None, b4=native is not None)
    model = expected(m)
    outcomes = []
    for c in (python, native):
        try:
            outcomes.append(execute(c, model))
        except Failure as exc:
            if "process limit" not in str(exc):
                raise
            outcomes.append(None)
    assert outcomes[0] == outcomes[1], ("compiler mismatch", m, code)
    actual = outcomes[0]
    if actual is None:
        return dict(row, status="incomplete")
    errors = {}
    for key, wanted in model.items():
        misses = [x for x,v in enumerate(wanted) if v != actual[key][x]]
        if misses:
            i = misses[0]
            errors[key] = dict(count=len(misses), first=i, got=encoded(actual[key][i]),
                               wanted=encoded(wanted[i]))
    return dict(row, status="wrong" if errors else "ok", errors=errors,
                outcomes=model_digest(actual), count=sum(map(len, actual.values())))


def setup(m):
    rows = read_log(ROOT / "requests" / (m+".jsonl"))
    assert rows and (rows[-1]["text"] == SUCCESS or len(rows) == 4)
    for i, row in enumerate(rows):
        assert row["task"] == m and row["text"] == respond(m, rows[:i], row["args"])
    actual = json.loads(rows[-1]["args"][1]) if rows[-1]["text"] == SUCCESS else contract(m)
    assert actual == contract(m)
    return actual


def seal(kit=None):
    cases, times = {}, {}
    for m in TASKS:
        request = setup(m)
        entry = dict(request=request, before=digest(source(m, initial(m))),
                     draft=digest(source(m, initial(m, True))), expected=model_digest(expected(m)),
                     prompt=digest(RULES+EXTRA+CONDITIONS[m]))
        if kit:
            start = perf_counter_ns()
            entry["report"] = report(m, initial(m, True), request)
            times[m] = perf_counter_ns()-start
        cases[m] = entry
    controls = {}
    if kit:
        for m in TASKS:
            tag = {}
            for name, code in (("fixed", reference(m)), ("old", initial(m)), ("draft", initial(m, True))):
                verdict = judge(kit,m,code)
                assert verdict["status"] == ("ok" if name == "fixed" else "wrong"), verdict
                tag[name] = verdict
            controls[m] = tag
        shifted = reference("P")+"|"+reference("P").split("|")[0]
        controls["shifted"] = judge(kit,"P",shifted)
        assert list(controls["shifted"]["errors"]) == ["risk"]
        assert controls["shifted"]["errors"]["risk"]["got"] == encoded(Trap("zero divisor","15:8"))
        # Correct projections, but possibly outside interval too.
        nonminimal = "512 + ((x * 3 + 2) % 43 + 76) % 84 + 84"
        controls["too_high"] = judge(kit, "W", nonminimal)
        assert "rule" in controls["too_high"]["errors"]
    return dict(modules=cases, seats=assignments(), controls=controls), times


def sealed(kit=None):
    actual, _ = seal(kit)
    saved = json.loads((ROOT / "sealed.json").read_text())
    if not kit:
        saved.pop("controls")
        actual.pop("controls")
        for record in saved["modules"].values():
            record.pop("report")
    assert saved == actual


def save(path, data):
    with path.open("x") as f:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=f)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.prepare and not args.kit):
        parser.error("keep assertions and prepare with a trusted --kit")
    if args.kit:
        stamp = verify_kit(args.kit)
    if args.prepare:
        data, times = seal(args.kit)
        save(ROOT / "sealed.json", data)
        save(ROOT / "preparation.json", dict(kit=stamp, draft_ns=times))
    else:
        sealed(args.kit)
    print("verified conditions and schedule")
