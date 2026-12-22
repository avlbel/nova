"""Replay the IR matcher offline. Retain the operands of its first rejected group."""

import json
import re
import sys
from unittest.mock import patch

from digit_query import ROOT

sys.path.insert(0, str(ROOT))
import digits01 as digits  # noqa: E402
from ir01 import optimize  # noqa: E402


def evidence(graph):
    observed = []
    original = digits.binary

    def trace(ir, node, op):
        left, right = original(ir, node, op)
        if op in ("/", "%"):
            observed.append((op, right))
        return left, right

    with patch.object(digits, "binary", trace):
        try:
            digits.match(graph)
        except digits.Keep as reason:
            if str(reason) == "same radix":
                last = observed[-4:]
                assert [op for op, _ in last] == ["/", "%", "/", "%"]
                return [
                    [n.site, int(n.tag) if n.op == "literal" else None] for _, n in last
                ]
    return None


def main():
    import tiktoken

    enc = tiktoken.get_encoding("o200k_base")

    def compact(row):
        return json.dumps(row, separators=(",", ":")) + "\n"

    def cost(row):
        return len(enc.encode_ordinary(compact(row)))

    reports = set()
    deltas = []
    for name, r in (("direct", 1048576), ("close", 2097152)):
        source = (ROOT / "versus_c/llvm01" / (name + ".nova")).read_text()
        hits = list(re.finditer(rf"\b{r}\b", source))
        for mode, changes in [
            *(("single", {i: str(r - 1)}) for i in range(len(hits))),
            ("both", {0: str(r - 1), 2: str(r - 1)}),
            ("expression", {0: f"({r} + 0)"}),
            ("original", {}),
            ("other", {i: "3" for i in range(len(hits))}),
        ]:
            text = source
            for i, replacement in sorted(changes.items(), reverse=True):
                hit = hits[i]
                text = text[: hit.start()] + replacement + text[hit.end() :]
            out, graphs = optimize(text, digits=True, compact=True)
            reason = out.trace["work"]["digits"]
            seen = evidence(graphs["work"])
            if mode == "original":
                assert reason["applied"] and seen is None
                continue
            assert out.build(True) == optimize(text, compact=True)[0].build(True)
            if mode == "other":
                assert reason["reason"] == "power of two" and seen is None
                continue
            assert reason == dict(applied=False, reason="same radix", operands=seen)
            reason = {key: value for key, value in reason.items() if key != "operands"}
            assert len(seen) == 4
            if mode == "expression":
                assert [x[1] for x in seen] == [None, r, r, r]
                continue
            first = min(changes) // 4 * 4
            for j, (site, value) in enumerate(seen, first):
                prefix = text[: hits[j].start()]
                assert (
                    site
                    == f"{prefix.count(chr(10)) + 1}:{len(prefix) - prefix.rfind(chr(10))}"
                )
                assert value == int(changes.get(j, r))
            extended = dict(reason, operands=seen)
            if mode == "single":
                reports.add(compact(extended))
                deltas.append(cost(extended) - cost(reason))
                if first == 0 and 0 in changes:
                    print(name, compact(extended).strip())
            else:
                assert [v for _, v in seen] == [r - 1, r, r - 1, r]
    print("distinct", len(reports), "additional tokens", min(deltas), max(deltas))
    assert len(reports) == len(deltas) == 12 and max(deltas) <= 64


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    main()
