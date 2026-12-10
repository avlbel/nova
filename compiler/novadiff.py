"""Compare the observable behavior of two Nova programs over keyboard events."""
import argparse
import json
import sys
from pathlib import Path

from finite_compare import counterexample
from novac import literal_key, read_checked_graph, require, unique_fields

ALL_KEYS = [chr(i) for i in range(32, 127)] + ["Escape"]


class ModelLimit(Exception):
    pass


def key_name(code):
    return {27: "Escape", 32: "Space"}.get(code, chr(code))


class NovaMachine:
    def __init__(self, path):
        _, functions = read_checked_graph(path)
        self.functions = {fn.name: fn for fn in functions}
        self.main = self.functions["@main"]
        fn = self.main
        reads = {n for n in fn.targets if fn.nodes[n]["op"] == "keyboard.read"}
        # At an input boundary retain exactly the old read values that can be used
        # on some path before their defining read executes again.
        self.live = {n: fn.needs[n] & reads for n in fn.targets}
        changed = True
        while changed:
            changed = False
            for n, edges in fn.targets.items():
                live = set().union(*(self.live[target] for target in edges.values()))
                live.discard(n)
                live.update(fn.needs[n] & reads)
                if live != self.live[n]:
                    self.live[n] = live
                    changed = True

    def arguments(self, fn, target, reads, params):
        values = dict(reads)

        def inputs(node):
            result = {}
            for port, (kind, v) in fn.sources[node].items():
                if kind == "from":
                    v = values[v]
                elif kind == "param":
                    v = params[v]
                elif kind == "key":
                    v = int(v)
                result[port] = v
            return result

        for node in fn.order:
            if node not in fn.needs[target] or node in fn.targets:
                continue
            args = inputs(node)
            op = fn.nodes[node]["op"]
            if op == "value":
                value = args["value"]
            elif op == "key.name":
                value = key_name(args["key"])
            elif op == "eq":
                value = args["left"] == args["right"]
            else:
                require(op == "call", f"unsupported value operation {op}")
                callee = self.functions[fn.nodes[node]["callee"]]
                value = self.arguments(callee, callee.entry, {}, args)["value"]
            values[node] = value
        return inputs(target)

    def advance(self, node, reads):
        fn = self.main
        output = []
        seen = set()
        while True:
            op = fn.nodes[node]["op"]
            if op == "keyboard.read":
                return (node, tuple((n, reads[n]) for n in sorted(self.live[node]))), tuple(output)
            # Reads cannot change between input boundaries. Revisiting a node here
            # implies an infinite internal loop even when that loop emits output.
            if node in seen:
                raise ModelLimit(f"internal loop at {node} before the next input or exit")
            seen.add(node)
            args = self.arguments(fn, node, reads, {})
            edge = "next"
            if op == "return":
                return None, tuple(output)
            if op == "if":
                edge = "then" if args["condition"] else "else"
            elif op in ("console.print_line", "audit.print_line"):
                channel = "screen" if op == "console.print_line" else "audit"
                output.append((channel, args["text"]))
            else:
                require(op == "jump", f"unsupported control operation {op}")
            node = fn.targets[node][edge]

    def start(self):
        return self.advance(self.main.entry, {})

    def step(self, state, key):
        node, saved = state
        reads = dict(saved)
        reads[node] = 27 if key == "Escape" else ord(key)
        return self.advance(self.main.targets[node]["next"], reads)


def keys(value, label, *, unique=False):
    require(isinstance(value, list) and all(literal_key(k) for k in value), f"invalid {label}")
    if unique:
        require(value and len(set(value)) == len(value), f"empty or repeated {label}")
    return value


def policy(path):
    if path is None:
        return lambda mode, key, events: (mode, events)
    spec = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    require(isinstance(spec, dict) and set(spec) == {"toggle", "public_keys", "mask"},
            "expected toggle, public_keys and mask")
    toggle, mask = spec["toggle"], spec["mask"]
    require(literal_key(toggle) and isinstance(mask, str), "invalid toggle or mask")
    public = set(keys(spec["public_keys"], "public_keys"))

    def observe(private, key, events):
        if key == toggle:
            return not private, events
        if private and key is not None and key not in public:
            return private, tuple((ch, mask if ch == "screen" else value) for ch, value in events)
        return private, events

    return observe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--contract", type=Path, help="privacy contract JSON; default compares exact traces")
    parser.add_argument("--keys", type=json.loads, default=ALL_KEYS, help="JSON alphabet; default all 96 Nova keys")
    parser.add_argument("--max-states", type=int, default=10000)
    parser.add_argument("--replay", type=json.loads, help="JSON array from a counterexample")
    args = parser.parse_args()
    try:
        alphabet = keys(args.keys, "alphabet", unique=True)
        require(args.max_states > 0, "max-states must be positive")
        if args.replay is not None:
            require(set(keys(args.replay, "replay")) <= set(alphabet), "replay key outside alphabet")
        result = counterexample(NovaMachine(args.before), NovaMachine(args.after), alphabet, False,
                                policy(args.contract), args.max_states, args.replay)
    except ModelLimit as exc:
        result = dict(status="inconclusive", reason=str(exc))
    except (OSError, ValueError, RecursionError) as exc:
        result = dict(status="error", reason=str(exc))
    result.update(alphabet_size=len(args.keys) if isinstance(args.keys,list) else None,
                  state_limit=args.max_states)
    print(json.dumps(result, ensure_ascii=False))
    return {"verified": 0, "replayed": 0, "counterexample": 1}.get(result["status"], 2)


if __name__ == "__main__":
    sys.exit(main())
