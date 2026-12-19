"""Independent expected values, including the position of the division in the old module."""
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.repair.case import CLIENTS, LIMITS, SPEC, OLD, BAD, module, convert
from trials.repair.native import build, invoke
from impact.batch.review import Cost, compile_one, observe, inspect
from impact.returns.effects import Trap

CONTROL = "if (x == 173 || x == 1119 || x == 1587 || x == 2467 || x == 3384) { return 99; }"
FIX = convert(CONTROL, "c")
DOMAIN = range(4096)


def expected(x):
    if x == 911:
        return 0
    return 99 if x in (173, 1119, 1587, 2467, 3384) else 1+(x & 63)


def client(name, x):
    if name == "ledger":
        return expected(x & 1023)
    if name == "risk":
        return Trap("zero divisor", "10:8") if x == 911 else 91//expected(x)
    if name == "dual":
        return expected(expected(x % 900))
    if name == "tail":
        return expected(x) if x >= 3600 else 0
    if name in ("north", "west", "rush", "south"):
        base, mult, mod = {"north": (1100,2,5), "west": (1550,3,7),
                           "rush": (2400,4,9), "south": (3300,5,11)}[name]
        return mult*expected(base+x)+x % mod
    i = int(name[4:])
    q, r = divmod(x, [59,113,127,149,181,227,307,421,577,619,757,997][i])
    return expected(r)*(1+q % (2+i))+x % (3+i)


def check_adapter(nova, actual):
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/"clients"
        names = ["rate", *CLIENTS]
        cost = Cost()
        compile_one(exe, module(nova), names, cost)
        assert observe(exe, 0, DOMAIN, cost) == actual, "native/adapter disagreement"
        mismatches = dict(rate_errors=sum(a != expected(x) for x, a in enumerate(actual)),
                          inside=0, outside=0, stopped=0, refused=0)
        for i, name in enumerate(CLIENTS, 1):
            xs = range(LIMITS[name]+1)
            for x, v in enumerate(observe(exe, i, xs, cost)):
                ref = client(name, x)
                if v != ref:
                    mismatches["inside" if x <= 2047 else "outside"] += 1
                    mismatches["stopped"] += int(isinstance(ref, Trap) or isinstance(v, Trap))
                    mismatches["refused"] += int(name == "dual")
        return mismatches


def controls():
    shifted = FIX.replace(" || x == 1587", " { return 99 }\nif x == 1587")
    extra = FIX.replace("173", "3801 || x == 173")
    for patch in (OLD, BAD, FIX, shifted, extra):
        with tempfile.TemporaryDirectory() as tmp:
            exe, _ = build(Path(tmp), "nova", patch)
            result = check_adapter(patch, invoke(exe, DOMAIN)[0])
        code, report = inspect([module(c).encode() for c in (OLD, patch)], SPEC,
                               run=True, reuse=True, chains=True)
        statuses = {r["entry"]: r["status"] for r in report["checks"]}
        assert code == 2 and statuses["dual"] == "unknown"
        assert {k for k, s in statuses.items() if s == "unknown"} == {"dual"}
        if patch == FIX:
            assert not any(result.values()) and "violation" not in statuses.values()
        elif patch == shifted:
            assert result["stopped"] == result["inside"] == 1 and statuses["risk"] == "violation"
        elif patch == extra:
            assert result["outside"] == 1 and not result["inside"] and "violation" not in statuses.values()
        else:
            assert result["rate_errors"] and result["inside"] and "violation" in statuses.values()
        print(patch == FIX, result)


if __name__ == "__main__":
    controls()
