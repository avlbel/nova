"""Breadth-first relational checking for deterministic event-driven programs."""
from collections import deque


def counterexample(before, after, keys, initial_policy, observe, max_states, replay=None):
    """start()/step() return (hashable state or None on exit, tuple of output events).
    observe(policy, key, old_outputs) returns (next policy, expected outputs).
    key=None denotes startup. A replay checks a single trace, not all traces.
    """
    left, old = before.start()
    right, new = after.start()
    policy, expected = observe(initial_policy, None, old)

    def difference(left, right, expected, actual):
        if expected != actual or (left is None) != (right is None):
            return dict(expected=expected, actual=actual, before_exited=left is None,
                        after_exited=right is None)

    diff = difference(left, right, expected, new)
    if diff:
        return dict(status="counterexample", keys=[], **diff)
    initial = (left, right, policy)
    if replay is not None:
        for i, key in enumerate(replay):
            if left is None:
                break
            left, old = before.step(left, key)
            right, new = after.step(right, key)
            policy, expected = observe(policy, key, old)
            diff = difference(left, right, expected, new)
            if diff:
                return dict(status="counterexample", keys=replay[:i+1], **diff)
        return dict(status="replayed", keys=replay)

    parents = {initial: None}
    todo = deque([initial])
    transitions = 0
    while todo:
        current = todo.popleft()
        left, right, policy = current
        if left is None:
            continue
        for key in keys:
            lnext, old = before.step(left, key)
            rnext, new = after.step(right, key)
            pnext, expected = observe(policy, key, old)
            transitions += 1
            diff = difference(lnext, rnext, expected, new)
            if diff:
                path = [key]
                while parents[current] is not None:
                    current, previous_key = parents[current]
                    path.append(previous_key)
                return dict(status="counterexample", keys=path[::-1], **diff)
            nxt = (lnext, rnext, pnext)
            if nxt not in parents:
                if len(parents) >= max_states:
                    return dict(status="inconclusive", reason="state limit", states=len(parents),
                                transitions=transitions)
                parents[nxt] = current, key
                todo.append(nxt)
    return dict(status="verified", states=len(parents), transitions=transitions)
