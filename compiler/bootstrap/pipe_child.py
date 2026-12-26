"""Private, synchronous benchmark child for a bounded set of library requests."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import sys

import nova01

ALLOWED = {
    "--check", "--inspect", "--compact-json", "--emit-c", "--opt-ir",
    "--partial", "--focus", "read", "first",
}

if __name__ == "__main__":
    original = sys.argv
    for index, line in enumerate(sys.stdin.buffer):
        flags = line.decode("ascii").split()
        if index >= 32 or not flags or not set(flags) <= ALLOWED:
            raise SystemExit(2)
        out, err = StringIO(), StringIO()
        sys.argv = ["nova01.py", "--library", *flags, "--diagnostics=json", "sample.nova"]
        try:
            with redirect_stdout(out), redirect_stderr(err):
                status = nova01.main()
        finally:
            sys.argv = original
        a, b = out.getvalue().encode(), err.getvalue().encode()
        target = sys.stdout.buffer
        target.write(f"{status} {len(a)} {len(b)}\n".encode("ascii"))
        target.write(a)
        target.write(b)
        target.flush()
        del a, b, out, err
