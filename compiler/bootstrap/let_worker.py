"""Private child only. One import, then five full calls with the same arguments."""

import io
import sys
import time

sys.argv[0] = "nova01.py"
start = time.perf_counter_ns()
import nova01  # noqa: E402
loaded = time.perf_counter_ns() - start

calls = []
output, errors = sys.stdout, sys.stderr
for _ in range(5):
    out, err = io.StringIO(), io.StringIO()
    try:
        sys.stdout, sys.stderr = out, err
        start = time.perf_counter_ns()
        status = nova01.main()
        elapsed = time.perf_counter_ns() - start
    finally:
        sys.stdout, sys.stderr = output, errors
    calls.append((elapsed, status, out.getvalue(), err.getvalue()))

import json  # noqa: E402

print(json.dumps([loaded, calls]))
