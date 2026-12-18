"""Choose an existing order before any answers. Offline validation uses the transfer sample."""
import argparse
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import read
from impact.guards.study import DOMAIN
from impact.mixture.cases import corpus
from impact.mixture.study import COUNT, LIMITS, verify_inputs
from impact.returns.effects import OPS
from impact.reuse.plan import analyze
from impact.staged.order import schedule
from impact.transfer.study import verify_file


@dataclass
class Gate:
    partners: dict
    candidates: list
    stable_sites: bool

    def decide(self, cap):
        if type(cap) is not int or cap < 0:
            raise ValueError("need a nonnegative limit")
        c = self.candidates
        k = min(len(c), (cap+1)//2)
        # With no differences in the first batch, split queues these arguments.
        queue = dict.fromkeys(c)
        for a in c[k:]:
            queue.update(self.partners[a])
        queue.update(dict.fromkeys(self.partners))
        taken = set(list(queue)[:cap])
        # Moving any subset of these keys earlier cannot displace another key.
        if all(self.partners[a].keys() <= taken for a in c[:k]):
            return "same-set"
        needed = set(c)
        for a in c:
            needed.update(self.partners[a])
        if self.stable_sites and len(needed) <= cap:
            return "cover"
        return "split"


def prepare(plan):
    if plan.reason:
        raise ValueError(plan.reason)
    partners = {}
    for x in DOMAIN:
        args = tuple(e.value(x) for e in plan.before.arguments)
        for a in args:
            partners.setdefault(a, {}).update(dict.fromkeys(b for b in args if a != b))
    candidates = [a for a in partners if plan.delta.matches(a)]
    def sites(program):
        return [op[-1] for op in program.code if op[0] in OPS]
    return Gate(partners, candidates, sites(plan.before) == sites(plan.after))


def check(case, plan, gate, decisions, saved, task):
    # Only the audit uses the numerical reference and the native results.
    def fetch(args):
        return {a: (case.value(a, 0), case.value(a, 1)) for a in args}

    answers = fetch(gate.partners)
    changed = {a for a, (v, w) in answers.items() if v != w}
    assert changed <= set(gate.candidates) and len(changed) == int(task["changed"])
    truth = {x: (case.reference(x, 0)[1], case.reference(x, 1)[1]) for x in DOMAIN}
    observed = {x for x, (v, w) in truth.items() if v != w}
    assert len(observed) == int(task["observed"])
    for cap, decision in decisions.items():
        row = saved[case.number, cap]
        selected = {}
        for method in ("packed", "split"):
            run = schedule(plan, method, cap, fetch)
            s = selected[method] = run.selection
            assert len(s.queries) == int(row["queries"])
            assert all(pair == truth[x] for x, pair in s.predictions.items())
            counts = dict(batches=len(run.batches), first=len(run.batches[0]),
                          outside=sum(a not in DOMAIN for a in s.queries),
                          evaluated=len(s.predictions), steps=s.steps, visible=len(s.visible),
                          forecast=int(bool(s.visible)), found1=int(s.xs[0] in observed),
                          found3=int(not observed.isdisjoint(s.xs)))
            assert all(int(row[method+"_"+k]) == value for k, value in counts.items())
        p, q = selected["packed"], selected["split"]
        if decision == "same-set":
            assert set(p.queries) == set(q.queries)
            assert (p.predictions, p.visible, p.xs) == (q.predictions, q.visible, q.xs)
        elif decision == "cover":
            assert gate.stable_sites and set(p.visible) == observed
        else:
            assert decision == "split"


def generate(matrix):
    tasks = read(HERE/"tasks.csv")
    rows = []
    for case in corpus():
        plan = analyze(*case.sources())
        gate = prepare(plan)
        decisions = {cap: gate.decide(cap) for cap in LIMITS}
        check(case, plan, gate, decisions, matrix, tasks[case.number])
        rows.append(dict(number=case.number, **{f"b{b}": d for b, d in decisions.items()}))
        if len(rows) % 128 == 0:
            print("checked", len(rows), file=sys.stderr, flush=True)
    return rows


def report(rows, matrix):
    assert [int(r["number"]) for r in rows] == list(range(COUNT))
    assert len(matrix) == COUNT*len(LIMITS)
    for cap in LIMITS:
        choices = [r[f"b{cap}"] for r in rows]
        counts = Counter(choices)
        assert counts.keys() <= {"same-set", "cover", "split"}
        print("B", cap, dict(counts))
        for allowed in ({"same-set"}, {"same-set", "cover"}):
            saved = 0
            stats = Counter()
            for n, choice in enumerate(choices):
                r = matrix[n, cap]
                mode = "packed" if choice in allowed else "split"
                saved += int(r["split_batches"])-int(r[mode+"_batches"])
                for key in ("forecast", "found1", "found3"):
                    score = int(r[mode+"_"+key])
                    base = int(r["split_"+key])
                    stats[key] += score
                    stats[key+"+"] += int(score > base)
                    stats[key+"-"] += int(score < base)
            assert not stats["forecast-"]
            print(" + ".join(sorted(allowed)), "saved", saved, dict(stats))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--out", type=Path, help="new CSV file")
    action.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("verification needs Python assertions")
    verify_inputs()
    data = {(int(r["number"]), int(r["cap"])): r for r in read(HERE/"matrix.csv")}
    path = args.out or HERE/"gate.csv"
    if args.out or args.verify:
        verify_file(path.parent, path.name, generate(data), bool(args.out))
    report(read(path), data)
