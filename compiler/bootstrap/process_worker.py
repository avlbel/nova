"""Private child of process_phases.py, executed with Python -S -c."""

import io
import sys
import time

sys.argv[0] = "nova01.py"
wall, cpu = time.monotonic_ns, time.process_time_ns
before = wall(), cpu()
import nova01  # noqa: E402
after = wall(), cpu()

calls = []
output, errors = sys.stdout, sys.stderr
for _ in range(5):
    out, err = io.StringIO(), io.StringIO()
    try:
        sys.stdout, sys.stderr = out, err
        t, c = wall(), cpu()
        status = nova01.main()
        duration = wall() - t, cpu() - c
    finally:
        sys.stdout, sys.stderr = output, errors
    calls.append((duration, status, out.getvalue(), err.getvalue()))

import json  # noqa: E402

print(json.dumps([before, after, calls]))
