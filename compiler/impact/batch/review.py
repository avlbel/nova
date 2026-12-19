"""Explicit finite contracts on pure consumers of one changed function. Trusted inputs only."""
import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.audit.verify import DRIVER, LIMIT, MAX, Failure, consume, encoded, route
from impact.checked import Checked, definitions
from nova01 import Error


@dataclass(frozen=True)
class Check:
    entry: str
    domain: range
    change: tuple | None

    def request(self):
        item = dict(entry=self.entry, lo=str(self.domain.start), hi=str(self.domain.stop-1))
        if self.change:
            item["change"] = list(map(str, self.change))
        return item


@dataclass
class Cost:
    builds: int = 0
    compile_ns: int = 0
    launches: int = 0


def load(text):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise Failure("duplicate JSON field")
        return obj
    return json.loads(text, object_pairs_hook=unique)


def parse(spec):
    def identifier(a):
        return isinstance(a, str) and re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", a)

    def number(x):
        return type(x) is int and 0 <= x <= MAX

    if (not isinstance(spec, dict) or set(spec) != {"target", "checks"}
            or not identifier(spec["target"]) or not isinstance(spec["checks"], list)
            or not 1 <= len(spec["checks"]) <= 32):
        raise Failure("expected one target and 1..32 checks")
    jobs = []
    for row in spec["checks"]:
        if not isinstance(row, dict) or set(row) not in (
                {"entry", "lo", "hi"}, {"entry", "lo", "hi", "change"}):
            raise Failure("expected entry, lo, hi and optional change")
        entry, lo, hi = row["entry"], row["lo"], row["hi"]
        if not identifier(entry) or any(t.entry == entry for t in jobs):
            raise Failure("invalid or duplicate entry")
        if not number(lo) or not number(hi) or not 1 <= hi-lo+1 <= 65536:
            raise Failure("invalid domain or more than 65536 inputs")
        c = row.get("change")
        if "change" in row and not (isinstance(c, list) and len(c) == 3 and all(map(number, c))
                                    and lo <= c[0] <= hi and c[1] != c[2]):
            raise Failure("expected one in-domain transition between distinct usize values")
        jobs.append(Check(entry, range(lo, hi+1), tuple(c) if c else None))
    if sum(len(t.domain) for t in jobs) > 131072:
        raise Failure("total input limit")
    return jobs


def driver(names):
    # The first word selects one consumer for the entire process.
    table = ", ".join("fn_"+name for name in names)
    prelude = ("static size_t (*const consumers[])(size_t) = {"+table+"};\n"
               "int main(void) {\n    size_t index;\n"
               '    if (scanf("%zu", &index) != 1 || index >= '+str(len(names))+') return 2;')
    return DRIVER.replace("int main(void) {", prelude).replace("fn_FUNCTION(x)", "consumers[index](x)")


def compile_one(exe, text, names, cost):
    code = definitions(text).code+driver(names)
    flags = []
    if os.getenv("LANE_SANITIZE"):
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    start = perf_counter_ns()
    sp.run(["cc", "-std=c11", "-O2", *flags, "-x", "c", "-", "-o", exe], input=code,
           text=True, capture_output=True, check=True, timeout=30, cwd=exe.parent)
    cost.compile_ns += perf_counter_ns()-start
    cost.builds += 1


def observe(exe, index, domain, cost):
    values = []
    for _ in range(LIMIT):
        rest = domain[len(values):]
        packet = str(index)+"\n"+"".join(f"{x}\n" for x in rest)
        cost.launches += 1
        p = sp.run([exe], cwd=exe.parent, input=packet, text=True, capture_output=True, timeout=10)
        values.extend(consume(p, rest.start, rest.stop))
        if len(values) == len(domain):
            return values
    raise Failure("process limit reached before domain end")


def contract(job, a, b):
    if len(a) != len(job.domain) or len(b) != len(job.domain):
        raise Failure("partial replay")

    def observation(x):
        offset = x-job.domain.start
        return dict(x=str(x), before=encoded(a[offset]), after=encoded(b[offset]))

    changed = job.change[0] if job.change else None
    extras = [x for x, v, w in zip(job.domain, a, b, strict=True) if x != changed and v != w]
    result = dict(other_count=len(extras), examples=[observation(x) for x in extras[:3]])
    if job.change:
        i = changed-job.domain.start
        result.update(required=(a[i], b[i]) == job.change[1:], observed=observation(changed))
    ok = not extras and result.get("required", True)
    return dict(status="matches-on-domain" if ok else "violation", **result)


def evaluate(texts, jobs, target, chains, shared, cost, *, reuse=False):
    """Values by consumer or an explicit refusal. No partial observation escapes."""
    if reuse:
        try:
            texts = [Checked(s) for s in texts]
        except (Error, ValueError, RecursionError, OverflowError):
            # Keep the original refusal reason and error precedence on invalid input.
            pass
    result = {}
    ready = []
    for job in jobs:
        path = route(*texts, job.entry, target, chains)
        if path.reason:
            result[job.entry] = path.reason
        else:
            ready.append(job)
    groups = [ready] if shared and ready else [[job] for job in ready]
    with tempfile.TemporaryDirectory() as tmp:
        exes = [Path(tmp)/s for s in ("before", "after")]
        for group in groups:
            for exe, text in zip(exes, texts, strict=True):
                compile_one(exe, text, [j.entry for j in group], cost)
            for i, job in enumerate(group):
                try:
                    result[job.entry] = tuple(observe(exe, i, job.domain, cost) for exe in exes)
                except Failure as exc:
                    result[job.entry] = str(exc)
                except (OSError, sp.SubprocessError):
                    result[job.entry] = "execution failed"
    return result


def inspect(raw, spec, *, run=False, chains=False, shared=True, cost=None, reuse=False):
    info = dict(sources=[sha256(s).hexdigest() for s in raw], chains=chains, limit=LIMIT)
    try:
        jobs = parse(spec)
        info["target"] = spec["target"]
        if len(raw) != 2 or not run:
            raise Failure("use --run only with two trusted sources")
        texts = [s.decode("utf-8") for s in raw]
        outcomes = evaluate(texts, jobs, spec["target"], chains, shared, cost or Cost(), reuse=reuse)
        checks = []
        for job in jobs:
            value = outcomes[job.entry]
            row = (dict(status="unknown", reason=value) if isinstance(value, str)
                   else contract(job, *value))
            checks.append(dict(**job.request(), **row))
        codes = ("matches-on-domain", "violation", "unknown")
        code = max(codes.index(r["status"]) for r in checks)
        return code, dict(**info, status=codes[code], checks=checks)
    except Failure as exc:
        reason = str(exc)
    except (OSError, sp.SubprocessError, Error, ValueError, RecursionError, OverflowError):
        reason = "analysis, build or execution failed"
    return 2, dict(**info, status="unknown", reason=reason)


def brief(result):
    """Render our own result for the reader next to the request. Never truncate checks."""
    labels = {"matches-on-domain": "выполнено", "violation": "нарушено", "unknown": "неизвестно"}

    def value(outcome):
        if isinstance(outcome, dict):
            return outcome["trap"]+"@"+outcome["site"]
        return outcome

    def observed(item):
        return item["x"]+"="+value(item["before"])+"→"+value(item["after"])

    checks = result.get("checks", [])
    heading = f'{result.get("target", "?")} {len(checks)} {labels[result["status"]]}'
    if not checks:
        return heading+" "+result["reason"]
    lines = [heading]
    for row in checks:
        line = f'{row["entry"]} {row["lo"]}..{row["hi"]} {labels[row["status"]]}'
        if "change" in row:
            x, old, new = row["change"]
            line += f" требуется {x}={old}→{new}"
        if row["status"] == "unknown":
            lines.append(line+" "+row["reason"])
            continue
        if "change" in row:
            line += " да" if row["required"] else " нет получено "+observed(row["observed"])
        line += f' прочих {row["other_count"]}'
        if row["other_count"]:
            line += " пример "+observed(row["examples"][0])
        lines.append(line)
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--chains", action="store_true")
    parser.add_argument("--reuse", action="store_true", help="reuse checked modules within this request")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--brief", action="store_true", help="show a summary next to the request")
    args = parser.parse_args()
    try:
        spec = load(args.manifest.read_text(encoding="utf-8"))
        raw = [args.before.read_bytes(), args.after.read_bytes()]
        code, result = inspect(raw, spec, run=args.run, chains=args.chains, reuse=args.reuse)
    except (OSError, ValueError, Failure, RecursionError):
        code, result = 2, dict(status="unknown", reason="invalid request or file")
    print(brief(result) if args.brief else json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return code


if __name__ == "__main__":
    sys.exit(main())
