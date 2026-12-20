"""A matched repeat of the historical million-key sum and hash using the CLI."""

from functools import cache, partial
import sys

from fusion import PAIRS, Nova, cli
from mixed import HERE, MAX, Kernel, Study, Case, invoke
from test_flow01 import MULTI
from versus_c.stream.measure import answer

SIZES = {31: 65536, 1024: 4096, 8191: 512, 1000000: 7}
ORDERS = ("original", "reverse", "grouped")
BRIDGE = """
void batch(size_t n,size_t *restrict xs,size_t *restrict out) {
    Array_0_usize events={.data=xs,.len=n};
    out[0]=fn_summary(&events);
}
"""
DRIVER = (HERE / "keys_driver.c").read_bytes()
ROLL = "(hash * 31 + k) % 1000003"
SIMPLE = MULTI.replace("(hash * 31 + keys[j]) % 1000003", "hash + keys[j]")
assert SIMPLE != MULTI


def kernels(simple):
    apps = {}
    for mode in ("base", "both", "wide", "lookup", "stream", "stream_wide"):
        apps[mode] = Nova(SIMPLE if simple else MULTI, mode, BRIDGE)
    for mode in ("c", "two", "cpp"):
        prefix = ("#define SIMPLE\n" if simple else "") + (
            "#define TWO_PASSES\n" if mode == "two" else ""
        )
        apps[mode] = Kernel(prefix + (HERE / "keys.c").read_text(), mode)
    for mode, suffix in (("go", "go"), ("rust", "rs"), ("goose", "goose")):
        text = (HERE / ("keys." + suffix)).read_text()
        formula = "(hash*31 + k) % 1000003" if mode == "go" else ROLL
        assert text.count(formula) == 1
        apps[mode] = Kernel(text.replace(formula, "hash + k") if simple else text, mode)
    return apps


@cache
def sample(n, order, seed=61):
    state = seed
    data = []
    for _ in range(n):
        state = (1664525 * state + 1013904223) % (1 << 32)
        data.append(state)
    if order == 1:
        data.reverse()
    if order == 2:
        data.sort(key=lambda x: x % 251)
    if order == 3:
        data[: min(4, n)] = [MAX, 0, 1, MAX - 1][:n]
    checksum = sum(i * x for i, x in enumerate(data, 1)) & MAX
    high = count = total = rolling = 0
    for x in data:
        k = x % 251
        high = max(high, k)
        count += int(k >= 100)
        total += k
        rolling = (rolling * 31 + k) % 1000003
    return [n, order, seed, checksum], (high + count + rolling, high + count + total)


def batch(n, order, simple, seed=61):
    args, results = sample(n, order, seed)
    return args, [results[simple], MAX, MAX, MAX]


def check(simple, exe, kernel):
    for n in (0, 1, 2, 3, 7, 8, 9, 31, 32, 33, 250, 251, 252, 1023, 32768, 1000000):
        for order in range(4):
            args, expected = batch(n, order, simple, seed=4294967295)
            assert invoke(exe, args, 2)[0] == expected, (kernel.mode, n, order)


def suite():
    cases = {}
    for simple, key in enumerate(("summary", "simple")):
        programs = kernels(simple)
        samples = {
            f"{n}-{tag}": (*batch(n, order, simple), reps)
            for n, reps in SIZES.items()
            for order, tag in enumerate(ORDERS)
        }
        assert answer(key, 1000000) == samples["1000000-original"][1][0]
        pairs = PAIRS + (("both", "lookup"), ("wide", "stream_wide"), ("c", "two"))
        cases[key] = Case(programs, samples, pairs, partial(check, simple))
    return Study(cases, 201250, 32, DRIVER)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if "--exact" in sys.argv:
        from versus_c.pipeline.report import ratios

        study = suite()
        groups = study.replay(HERE / "keys")
        for (case, tool, key, a, b), rows in sorted(groups.items()):
            if key == "1000000-original" and a == "both" and b == "stream":
                r = ratios(rows)
                print(
                    case,
                    tool,
                    "regression",
                    r[0] > 1.10 and min(r[1:]) > 1,
                    "ratios",
                    *r,
                )
    else:
        cli(suite(), HERE / "keys", SIZES, ORDERS, ("both", "lookup"))
