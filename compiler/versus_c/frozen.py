"""Read the six rejected graph inputs only when replaying a frozen corpus."""

from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = "0d06538b73ddff7ff14951d13cd63d395c1e3ab8"
ARCHIVED = {
    "examples/call.nova",
    "examples/hello.nova",
    "examples/loop-q-exit.nova",
    "examples/loop.nova",
    "examples/privacy/after.nova",
    "examples/privacy/before.nova",
}


def source(name, available=None):
    if name not in ARCHIVED:
        if available is not None:
            return available[name]
        return (ROOT / name).read_bytes().decode()

    try:
        raw = subprocess.check_output(
            ["git", "cat-file", "blob", f"{SNAPSHOT}:compiler/{name}"],
            cwd=ROOT,
            stderr=subprocess.PIPE,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(
            f"Missing archived input {name} at {SNAPSHOT}. "
            "In a Git checkout run: git fetch origin archive/graph-prototype"
        ) from exc
    return raw.decode()
