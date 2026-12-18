"""Use target differences only to reorder existing, mandatory paired probes."""
from impact.budget.priority import preference
from impact.budget.sampling import select


def rank(effects, delta, fetch, cap, priority):
    preferred, checks = preference(effects) if priority else (None, 0)
    stats = dict(tested=0, candidates=0, guards=0, checks=checks)

    def candidate(arg):
        useful, n = delta.probe(arg)
        stats["tested"] += 1
        stats["candidates"] += int(useful)
        stats["guards"] += n
        return useful

    s = select(effects, "scan", cap, fetch, preferred=preferred,
               candidate=None if delta.reason else candidate)
    return s, stats
