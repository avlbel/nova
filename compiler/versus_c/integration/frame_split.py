"""Control outlining and root inlining while retaining the exported C symbol."""

from collections import Counter
import re

from versus_c.integration.frame_probe import lower, candidate, change
from ir01 import optimize
from nova01 import ctype
from propagate01 import Output


class Split(Output):
    def checked_function(self, k, params, ret, body):
        f = super().checked_function(k, params, ret, body)
        graph = self.lookup.get(k)
        if self.trace[k]["fused"] and candidate(graph, self.plans[k]):
            args = (
                ", ".join(ctype(t) + " v_" + name for name, t in params.items())
                or "void"
            )
            call = ", ".join("v_" + name for name in params)
            original = "\n".join(f.lines)
            if change(graph, f, "split", f"nova_slow_{k}({call})"):
                self.slow[k] = (
                    f"static __attribute__((noinline)) {ctype(ret)} nova_slow_{k}({args}) {{\n"
                    + original
                    + "\n}\n"
                )
        return f

    def finish_function(self, k, params, ret, body, f):
        super().finish_function(k, params, ret, body, f)
        if k in self.slow:
            self.done[k] = self.slow[k] + self.done[k]


def split(source, pack=True):
    c, _ = optimize(
        source, prove_count=True, prove_sum=True, stream=True, pack=pack, compact=True
    )
    out = Split(source, compact=True, _parsed=c.program)
    out.plans, out.lookup, out.narrow = c.plans, c.lookup, Counter()
    out.eliminate = True
    out.trace, out.slow = {}, {}
    return out.build(True), list(out.slow)


def force(source):
    text, changed = lower(source, "probe")
    for signature in ("NStack *root_", "NStack *at_", "void reserve_stack("):
        target = "static inline " + signature
        assert target in text
        text = text.replace(
            target, "static inline __attribute__((always_inline)) " + signature
        )
    return text, changed


def direct(text):
    # In C11 extern inline with an inline definition supplies an external symbol.
    result, count = re.subn(
        r"^size_t fn_",
        r"extern inline __attribute__((always_inline)) size_t fn_",
        text,
        flags=re.MULTILINE,
    )
    assert count > 0
    return result
