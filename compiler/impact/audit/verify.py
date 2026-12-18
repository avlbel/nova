"""Opt-in bounded replay of a pair of trusted Nova 0.1 modules with a pure review plan."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.guards.study import DOMAIN
from impact.returns.effects import MAX, Trap
from impact.witness.examples import NAMES, texts
from impact.witness.probe import Failure, encoded, outcome
from impact.witness.routes import route
from nova01 import Compiler

LIMIT = 8
DRIVER = r"""
_Static_assert(sizeof(size_t) == 8, "expected 64-bit usize");
int main(void) {
    size_t x;
    while (scanf("%zu", &x) == 1) {
        if (printf("@%zu\n", x) < 0 || fflush(stdout)) return 3;
        size_t answer = fn_FUNCTION(x);
        if (printf("=%zu\n", answer) < 0 || fflush(stdout)) return 3;
    }
    return ferror(stdin) ? 4 : 0;
}
"""


def consume(p, first, stop):
    """A started input lacking a result is legal only on a recognized Nova abort."""
    if not p.stdout.endswith("\n"):
        raise Failure("truncated output")
    lines = p.stdout[:-1].split("\n")
    aborted = p.returncode == -signal.SIGABRT
    if aborted:
        trap = outcome(subprocess.CompletedProcess([], p.returncode, "", p.stderr))
        if not isinstance(trap, Trap) or len(lines) % 2 != 1:
            raise Failure("missing trap marker")
    elif p.returncode or p.stderr or len(lines) != 2*(stop-first):
        raise Failure("incomplete or unexpected process outcome")
    values = []
    for i in range(0, len(lines), 2):
        x = first + i//2
        if x >= stop or lines[i] != f"@{x}":
            raise Failure("input marker mismatch")
        if i+1 == len(lines):
            values.append(trap)
        else:
            line = lines[i+1]
            if not re.fullmatch(r"=(?:0|[1-9][0-9]{0,19})", line) or int(line[1:]) > MAX:
                raise Failure("invalid usize result")
            values.append(int(line[1:]))
    return values


def execute(src, entry):
    code = Compiler(src).build(library=True)
    if not re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", entry):
        raise Failure("expected an ASCII identifier")
    flags = []
    if os.getenv("LANE_SANITIZE"):
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/"run"
        subprocess.run(["cc", "-std=c11", "-O2", *flags, "-x", "c", "-", "-o", exe],
                       input=code+DRIVER.replace("FUNCTION", entry), cwd=tmp,
                       capture_output=True, text=True, timeout=15, check=True)
        values = []
        for count in range(1, LIMIT+1):
            rest = DOMAIN[len(values):]
            p = subprocess.run([exe], cwd=tmp, input="".join(f"{x}\n" for x in rest),
                               capture_output=True, text=True, timeout=10)
            values.extend(consume(p, rest.start, rest.stop))
            if len(values) == len(DOMAIN):
                return values, count
    raise Failure("process limit reached before domain end")


def evaluate(raw, entry, target, chains):
    a, b = (s.decode("utf-8") for s in raw)
    plan = route(a, b, entry, target, chains)
    if plan.reason:
        raise Failure(plan.reason)
    return execute(a, entry), execute(b, entry)


def summarize(left, right):
    (a, n), (b, m) = left, right
    if len(a) != len(DOMAIN) or len(b) != len(DOMAIN):
        raise Failure("partial replay")
    changed = [x for x, v, w in zip(DOMAIN, a, b) if v != w]
    stats = dict(processes=[n, m], changed=len(changed))
    if not changed:
        return 1, dict(status="same-on-domain", **stats)
    x = changed[0]
    return 0, dict(status="difference", x=x, before=encoded(a[x]), after=encoded(b[x]), **stats)


def inspect(before, after, *, entry="output", target="core", run=False, chains=False):
    raw = before, after
    meta = dict(sources=[sha256(s).hexdigest() for s in raw], entry=entry, target=target,
                domain=[DOMAIN.start, DOMAIN.stop-1], limit=LIMIT)
    try:
        if not run:
            raise Failure("use --run only with trusted sources")
        code, result = summarize(*evaluate(raw, entry, target, chains))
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
    parser.add_argument("--chains", action="store_true")
    parser.add_argument("--run", action="store_true", help="compile and run trusted programs")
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
    code, report = inspect(*raw, entry=args.entry, target=args.target, run=args.run, chains=args.chains)
    print(json.dumps(report, separators=(",", ":"), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
