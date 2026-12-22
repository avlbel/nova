"""Check if an agent can distinguish a one-literal change from the IR report alone."""

from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from digit_query import ROOT, historical


def invoke(folder, source, action, digits=True):
    (folder / "sample.nova").write_text(source)
    cmd = [
        sys.executable,
        "-S",
        folder / "d133" / "warm" / "nova01.py",
        "sample.nova",
        "--library",
        "--opt-ir",
        action,
    ]
    if digits:
        cmd.append("--ir-digits")
    p = sp.run(
        cmd, cwd=folder, env={"PATH": ""}, capture_output=True, check=True, timeout=20
    )
    assert not p.stderr
    return p.stdout


def check(folder, name, radix, expected):
    original = (ROOT / "versus_c/llvm01" / (name + ".nova")).read_text()
    baseline = invoke(folder, original, "--inspect")
    assert json.loads(baseline)["work"]["ir"]["digits"]["applied"]
    sites = []
    reports = set()
    emissions = set()
    for hit in re.finditer(rf"\b{radix}\b", original):
        start, end = hit.span()
        prefix = original[:start]
        source = prefix + str(radix - 1) + original[end:]
        line, column = prefix.count("\n") + 1, start - prefix.rfind("\n")
        lines = source.splitlines(keepends=True)
        changed = lines[line - 1]
        assert changed[column - 1 :].startswith(str(radix - 1))
        lines[line - 1] = (
            changed[: column - 1]
            + str(radix)
            + changed[column - 1 + len(str(radix - 1)) :]
        )
        assert "".join(lines) == original
        sites.append(f"{line}:{column}")
        report = invoke(folder, source, "--inspect")
        assert json.loads(report)["work"]["ir"]["digits"] == {
            "applied": False,
            "reason": "same radix",
        }
        reports.add(report)
        code = invoke(folder, source, "--emit-c")
        assert code == invoke(folder, source, "--emit-c", False)
        emissions.add(code)
    print(name, sites, "reports", len(reports), "emissions", len(emissions))
    assert len(set(sites)) == len(emissions) == expected and len(reports) == 1
    print("report sha256", sha256(reports.pop()).hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with TemporaryDirectory() as work:
        historical(Path(work))
        check(Path(work), "direct", 1048576, 8)
        check(Path(work), "close", 2097152, 4)
