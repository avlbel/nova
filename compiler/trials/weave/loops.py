"""Print batch disassembly for representative builds, checking identity first."""

from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.pick.programs import build
from trials.weave.case import HERE
from trials.weave.measure import final_programs, source
from versus_c.calls.measure import read


def report(folder):
    apps, _ = final_programs()
    saved = {r["name"]: r for r in read(HERE / "native/builds.csv")}
    for name in ("c_A", "nova_A_B", "c_B", "nova_B_B", "rust_B"):
        target = folder / name
        info = build(target, *apps[name], False, source=source)
        if any(info[k] != saved[name][k] for k in ("source", "driver")):
            raise ValueError("different source: " + name)
        print(
            name,
            "same binary" if info["binary"] == saved[name]["binary"] else "different binary",
            flush=True,
        )
        subprocess.run(
            ["objdump", "-d", "-Mintel", "--disassemble=batch", "app"], cwd=target, check=True
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        report(Path(tmp))
