"""One-site mutations. No LLM-generated timing or edit-success estimates."""
import csv
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from bench import CC, MODES, compile_study, external, source
from prototype import DOMAINS, bits

# A case names the original site, replacement, field and required upper bound.
CHANGES = [
    ("world", "energy: 7 }", "energy: 8 }", "energy", 8),
    ("world", "energy: 7 }", "energy: 256 }", "energy", 256),
    ("world", "x: b % 4096", "x: 4096", "x", 4096),
    ("world", "x: b % 4096", "x: 65536", "x", 65536),
    ("world", "actor.energy - 1", "8", "energy", 8),
    ("cache", "(a * 97 + 11) % 65521", "65521", "value", 65521),
]


def execute(d, code, call):
    exe = d / "probe"
    sp.run(CC + ["-x", "c", "-", "-o", exe], text=True, check=True,
           input=code + '\nint main(void){printf("%zu\\n",' + call + ');}\n')
    return sp.run([exe], cwd=d, capture_output=True, text=True)


def run(d):
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("kind edit mode result bits".split())
    for kind, old, new, field, number in CHANGES:
        for mode in MODES:
            text = source(kind, mode)
            assert text.count(old) == 1
            should_fail = mode == "range" or (mode == "fixed" and number in (256, 65536))
            try:
                code, widths, _ = compile_study(text.replace(old, new), mode)
            except ValueError as exc:
                if not should_fail or field + " exceeds" not in str(exc):
                    raise
                out.writerow([kind, old + " => " + new, mode, "rejected", ""])
                # Now treat exactly the same change as an intentional extension.
                prior = DOMAINS[kind][field]
                def annotation(n):
                    return f"u{bits(n)}" if mode == "fixed" else f"int[0..{n}]"
                needle = f"{field}: {annotation(prior)}"
                assert text.count(needle) == 1
                extended = text.replace(needle, f"{field}: {annotation(number)}")
                code, widths, _ = compile_study(extended.replace(old, new), mode)
            else:
                assert not should_fail
            p = execute(d, code, "fn_run(5000,1741,7)")
            p.check_returncode()
            if mode == "usize":
                baseline = p.stdout
            assert p.stdout == baseline
            out.writerow([kind, old + " => " + new, mode, "after extension" if should_fail else "accepted", widths[field]])
    for value in (7, 8, 255, 256, 4294967297):
        for mode in MODES:
            code, widths, guards = compile_study(external(source("world", mode)), mode)
            assert guards == int(mode in ("fixed", "range"))
            p = execute(d, code, f"fn_run(5000,1741,7,{value}ULL)")
            trap = (mode == "fixed" and value > 255) or (mode == "range" and value > 7)
            if trap:
                assert p.returncode and "Nova trap: energy exceeds" in p.stderr
            else:
                p.check_returncode()
                if mode == "usize":
                    baseline = p.stdout
                assert p.stdout == baseline
            out.writerow(["input", value, mode, "trap" if trap else "accepted", widths["energy"]])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
