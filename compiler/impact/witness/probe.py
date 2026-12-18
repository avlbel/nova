"""Experimental Nova 0.1 review of two UTF-8 modules. Default: plan only, no C execution."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import signal
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.guards.study import DOMAIN
from impact.returns.effects import MAX, Trap
from impact.returns.native import compiled
from impact.witness.routes import route
from impact.witness.examples import NAMES, texts


class Failure(Exception):
    """No conclusion can be drawn from this execution."""


def outcome(process):
    code, stdout, stderr = process.returncode, process.stdout, process.stderr
    if code == 0 and not stderr and re.fullmatch(r"(?:0|[1-9][0-9]{0,19})\n", stdout):
        value = int(stdout)
        if value <= MAX:
            return value
    if code == -signal.SIGABRT and not stdout:
        match = re.fullmatch(r"([1-9][0-9]*:[1-9][0-9]*): Nova trap: (overflow|zero divisor)\n", stderr)
        if match:
            return Trap(match[2], match[1])
    raise Failure("unexpected process outcome")


def encoded(value):
    if isinstance(value, Trap):
        return dict(trap=value.reason, site=value.site)
    return str(value)


def ask(left, right, args):
    # A single argument per process isolates a possible trap from the rest of the batch.
    a = left(args, single=True)
    b = right(args, single=True)
    return {x: (outcome(a[x]), outcome(b[x])) for x in args}


def review(raw, entry, target, method, execute, budget, probes, details, chains):
    if method not in ("direct", "packed", "split"):
        raise Failure("unknown method")
    if type(probes) is not int or not 1 <= probes <= (64 if method == "direct" else 3):
        raise Failure("invalid consumer probe limit")
    if method == "direct" and budget is not None:
        raise Failure("direct needs no target budget")
    if method != "direct" and not execute:
        raise Failure("target requests require --run")
    if method != "direct" and budget is None:
        budget = 64
    if budget is not None and (type(budget) is not int or not 1 <= budget <= len(DOMAIN)):
        raise Failure("invalid target budget")
    a, b = (s.decode("utf-8") for s in raw)
    plan = route(a, b, entry, target, chains)
    if plan.reason:
        raise Failure(plan.reason)
    predictions, batches, answers = {}, [], {}
    if method == "direct":
        xs = plan.direct()[:probes]
    else:
        with compiled(a, target) as old, compiled(b, target) as new:
            r = plan.request(method, budget, lambda args: ask(old, new, args))
        xs, predictions = r.selection.xs[:probes], r.selection.predictions
        batches, answers = r.batches, r.answers

    result = dict(domain=[DOMAIN.start, DOMAIN.stop-1], budget=budget or 0,
                  batches=[len(batch) for batch in batches], probes=xs)
    if plan.delta is not None:
        result["path"] = "chain"
    if details:
        result["detail"] = dict(orders=[list(map(str, batch)) for batch in batches],
                                answers={str(k): list(map(encoded, pair)) for k, pair in answers.items()},
                                inputs=[dict(x=x, possible=[str(a) for a in plan.arguments(x)],
                                             prediction=list(map(encoded, predictions[x]))
                                             if x in predictions else None) for x in xs])
    if not execute:
        return 0, dict(status="planned", **result)
    with compiled(a, entry) as old, compiled(b, entry) as new:
        observed = ask(old, new, tuple(xs))
    for x, pair in observed.items():
        if x in predictions and predictions[x] != pair:
            raise Failure("prediction disagrees with consumer")
    if details:
        for record in result["detail"]["inputs"]:
            record["observed"] = list(map(encoded, observed[record["x"]]))
    for x in xs:
        v, w = observed[x]
        if v != w:
            return 0, dict(status="difference", x=x, before=encoded(v), after=encoded(w),
                           predicted=x in predictions, **result)
    return 1, dict(status="inconclusive", **result)


def inspect(before, after, *, entry="output", target="core", method="direct", execute=False,
            budget=None, probes=3, details=False, chains=False):
    raw = before, after
    meta = dict(sources=[sha256(s).hexdigest() for s in raw], entry=entry, target=target, method=method)
    try:
        code, result = review(raw, entry, target, method, execute, budget, probes, details, chains)
        return code, dict(**meta, **result)
    except Failure as exc:
        reason = str(exc)
    except UnicodeDecodeError:
        reason = "invalid UTF-8"
    except (OSError, subprocess.SubprocessError):
        reason = "build or execution failed"
    except (ValueError, RecursionError, OverflowError):
        reason = "analysis or response error"
    return 2, dict(**meta, status="unknown", reason=reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="before.nova after.nova")
    parser.add_argument("--example", choices=NAMES)
    parser.add_argument("--entry", default="output")
    parser.add_argument("--target", default="core")
    parser.add_argument("--method", choices=("direct", "packed", "split"), default="direct")
    parser.add_argument("--budget", type=int, help="target arguments for packed or split, 1..2048, default 64")
    parser.add_argument("--probes", type=int, default=3, help="1..3, up to 64 for direct")
    parser.add_argument("--chains", action="store_true", help="try a guarded single-call path after refusal")
    parser.add_argument("--details", action="store_true", help="include orders and observations")
    parser.add_argument("--run", action="store_true", help="compile and run trusted sources with cc")
    args = parser.parse_args()
    if args.example:
        if args.files:
            parser.error("choose either --example or two files")
        raw = [s.encode() for s in texts(args.example)]
    else:
        if len(args.files) != 2:
            parser.error("expected two files or --example")
        try:
            raw = [p.read_bytes() for p in args.files]
        except OSError:
            print(json.dumps(dict(status="unknown", reason="source read failed")))
            return 2
    code, result = inspect(*raw, entry=args.entry, target=args.target, method=args.method,
                           execute=args.run, budget=args.budget, probes=args.probes, details=args.details, chains=args.chains)
    print(json.dumps(result, separators=(",", ":"), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
