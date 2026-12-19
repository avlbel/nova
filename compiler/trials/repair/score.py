"""Reproduce the observed exchange, public tests and hidden client checks."""
import argparse
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.repair.case import (ARM, HERE, LAUNCH, OLD, SPEC, convert, digest, module, prices)
from trials.repair.native import build, invoke, source
from trials.repair.oracle import DOMAIN, check_adapter, controls
from trials.repair.play import answer, token_counter
from versus_c.calls.measure import read, write

ORDERS = ("random", "grouped")
MAX_KIB = 32 * 1024


def efficiency(costs, successes):
    pairs = list(zip(costs, successes, strict=True))
    count = sum(ok for _, ok in pairs)
    return sum(c for c, _ in pairs)/count if count else None


def eligible(correct, stats, limit=1.10):
    return bool(correct and set(stats) == set(ORDERS) and
                all(0 < ratio <= limit and 0 < peak <= MAX_KIB for ratio, peak in stats.values()))


def load_sessions():
    assert digest((HERE/"oracle.py").read_text()) == (HERE/"closed.sha256").read_text().split()[0]
    logs = json.loads((HERE/"sessions.json").read_text())
    sealed = json.loads((HERE/"sealed.json").read_text())
    assert list(logs) == list(ARM) and ARM == sealed["arms"]
    for s, log in logs.items():
        assert log[0]["sha256"] == sealed["packets"][s]
        assert log[0]["args"] == ["start"] and log[-1]["args"][0] == "final"
        assert 0 < len(log) <= 6 and log[-1]["start"]-log[0]["end"] <= 240*10**9
        assert sum(e["tokens"] for e in log) <= 2400
        assert all(0 <= e["start"] <= e["end"] for e in log)
        assert all(a["end"] <= b["start"] for a, b in zip(log, log[1:]))
    return logs


def submissions(log):
    first, = [e for e in log if e["args"][0] == "first"]
    final = log[-1]["args"][1]
    return first, first["args"][1] if final == "same" else final


def language(seat):
    return "nova" if ARM[seat] == "report" else ARM[seat]


def exchange():
    sealed = json.loads((HERE/"sealed.json").read_text())
    tokens = token_counter()
    assert sealed["prices"] == prices(tokens) and sealed["module_tokens"] == tokens(module(OLD))
    assert sealed["spec_tokens"] == tokens(json.dumps(SPEC, separators=(",", ":")))
    for s, log in load_sessions().items():
        intro = sealed["launch"][s]
        assert intro == tokens(LAUNCH.format(tool="work/repair/"+s))
        for i, e in enumerate(log):
            status, text = answer(s, log[:i], e["args"], tokens)
            assert (status, tokens(text+"\n"), digest(text+"\n")) == (e["status"], e["tokens"], e["sha256"])
        first, final = submissions(log)
        inbound = intro + sum(e["tokens"] for e in log)
        outbound = sum(tokens(" ".join(e["args"])) for e in log)
        yield dict(seat=s, arm=ARM[s], commands=len(log), received=inbound, sent=outbound,
                   total=inbound+outbound, public=first["status"],
                   revised=int(first["args"][1] != final),
                   first_ns=first["start"]-log[0]["end"], feedback_ns=first["end"]-first["start"],
                   total_ns=log[-1]["end"]-log[0]["end"])


def hidden():
    seen = {}
    for s, log in load_sessions().items():
        first, final = submissions(log)
        lang = language(s)
        for stage, code in (("first", first["args"][1]), ("final", final)):
            if (lang, code) not in seen:
                scores = dict(rate_errors="", inside="", outside="", stopped="", refused="")
                try:
                    nova = convert(code, lang)
                except ValueError:
                    status = "format"
                else:
                    with tempfile.TemporaryDirectory() as tmp:
                        try:
                            exe, _ = build(Path(tmp), lang, code)
                        except sp.CalledProcessError:
                            status = "build"
                        else:
                            actual = invoke(exe, DOMAIN)[0]
                            scores = check_adapter(nova, actual)
                            status = "wrong" if any(scores.values()) else "ok"
                seen[lang, code] = dict(status=status, **scores)
            yield dict(seat=s, stage=stage, code_sha256=digest(code), **seen[lang, code])


def candidates():
    """Only final successful sources can enter the speed test. Group exact repeats."""
    rows = read(HERE/"checks.csv")
    logs = load_sessions()
    assert [(r["seat"], r["stage"]) for r in rows] == [(s,t) for s in ARM for t in ("first","final")]
    programs, group = {}, {}
    for s, log in logs.items():
        first, code = submissions(log)
        before, after = [r for r in rows if r["seat"] == s]
        assert before["code_sha256"] == digest(first["args"][1]) and after["code_sha256"] == digest(code)
        if after["status"] != "ok":
            continue
        assert all(int(after[k]) == 0 for k in ("rate_errors", "inside", "outside", "stopped", "refused"))
        lang = language(s)
        key = (lang, source(lang, code))
        leader = group.setdefault(key, s)
        programs[s] = (leader, lang, code)
    return programs


def verify_or_write(root):
    if root:
        root.mkdir()
    for name, items in (("costs.csv", exchange()), ("checks.csv", hidden())):
        records = list(items)
        if root:
            write(root/name, records)
        else:
            assert read(HERE/name) == [{k:str(v) for k,v in row.items()} for row in records]
        print(name, len(records))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--verify", action="store_true")
    action.add_argument("--run", type=Path)
    opt = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if opt.verify or opt.run:
        controls()
        verify_or_write(opt.run)
    else:
        from trials.repair.measure import report
        report(HERE)
