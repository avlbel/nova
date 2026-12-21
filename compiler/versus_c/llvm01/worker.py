"""Private, single-client experiment. Only compile the fixture in its scratch dir."""

import json
from pathlib import Path
import resource
import subprocess as sp
import sys
import tempfile

from common import compile_one


def serve(tool, host=None, *, array_stack=False):
    source = Path("input.nova")
    for number, line in enumerate(sys.stdin):
        if line != f"{number}\n":
            raise ValueError("unexpected request number")
        try:
            with tempfile.TemporaryDirectory(dir=".") as scratch:
                app = Path(scratch) / "app"
                phases = compile_one(
                    tool, source, app, host=host, array_stack=array_stack
                )
                app.with_suffix(".o").replace("app.o")
                app.replace("app")
            answer = dict(ok=True, **phases)
        except (ValueError, RecursionError, OSError, sp.CalledProcessError) as error:
            answer = dict(ok=False, error=str(error))
        answer["seq"] = number
        answer["children"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    # No public protocol. The parent starts one worker in a new private
    # temporary directory, with no user-controlled filenames or flags.
    if (
        len(sys.argv) not in (2, 3)
        or sys.argv[1] not in ("gcc", "clang", "llvm")
        or any(p.name != "input.nova" for p in Path(".").iterdir())
    ):
        raise SystemExit("use warm.py with a fresh temporary directory")
    stack = sys.argv[2:] == ["--array-stack"]
    host = Path(sys.argv[2]) if len(sys.argv) == 3 and not stack else None
    serve(sys.argv[1], host, array_stack=stack)
