"""One required transition and an unchanged frame on the replay domain."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.audit.verify import DOMAIN, MAX, Failure, NAMES, encoded, evaluate, texts


def validate(request):
    x, old, new = request
    if x not in DOMAIN or not 0 <= old <= MAX or not 0 <= new <= MAX or old == new:
        raise Failure("expected one in-domain change between distinct usize values")


def judge(a, b, request):
    validate(request)
    if len(a) != len(DOMAIN) or len(b) != len(DOMAIN):
        raise Failure("partial replay")
    x, old, new = request

    def observed(i):
        return dict(x=i, before=encoded(a[i]), after=encoded(b[i]))

    required = (a[x], b[x]) == (old, new)
    others = [i for i in DOMAIN if i != x and a[i] != b[i]]
    ok = required and not others
    return (0 if ok else 1), dict(status="matches-on-domain" if ok else "violation",
                                  required=required, observed=observed(x), other_count=len(others),
                                  examples=[observed(i) for i in others[:3]])


def check(raw, request, *, entry="output", target="core", run=False):
    x, old, new = request
    meta = dict(sources=[sha256(s).hexdigest() for s in raw], entry=entry, target=target,
                domain=[DOMAIN.start, DOMAIN.stop-1],
                expected=dict(x=x, before=str(old), after=str(new)))
    try:
        validate(request)
        if not run:
            raise Failure("use --run only with trusted sources")
        (a, n), (b, m) = evaluate(raw, entry, target, False)
        code, result = judge(a, b, request)
        return code, dict(**meta, processes=[n, m], **result)
    except Failure as exc:
        reason = str(exc)
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError, OverflowError):
        reason = "analysis, build or execution failed"
    return 2, dict(**meta, status="unknown", reason=reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="before.nova after.nova")
    parser.add_argument("--example", choices=NAMES)
    parser.add_argument("--change", nargs=3, type=int, required=True, metavar=("X", "OLD", "NEW"))
    parser.add_argument("--entry", default="output")
    parser.add_argument("--target", default="core")
    parser.add_argument("--run", action="store_true", help="compile and run trusted programs")
    args = parser.parse_args()
    if args.example and not args.files:
        raw = [s.encode() for s in texts(args.example)]
    elif not args.example and len(args.files) == 2:
        try:
            raw = [p.read_bytes() for p in args.files]
        except OSError:
            print(json.dumps(dict(status="unknown", reason="source read failed")))
            return 2
    else:
        parser.error("choose either --example or two files")
    code, report = check(raw, args.change, entry=args.entry, target=args.target, run=args.run)
    print(json.dumps(report, separators=(",", ":"), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
