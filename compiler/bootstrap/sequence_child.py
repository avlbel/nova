"""Private, single-threaded test child. Replace only the scratch sample.nova."""

import io
import json
import os
from pathlib import Path
import sys

import nova01


def run(body, flags):
    path = Path("sample.nova")
    path.write_text(body, encoding="utf-8")
    stamp = 1700000000000000000
    os.utime(path, ns=(stamp, stamp))
    assert path.stat().st_mtime_ns == stamp
    argv, output, errors = sys.argv, sys.stdout, sys.stderr
    out, err = io.StringIO(), io.StringIO()
    try:
        sys.argv = ["nova01.py", "--library", *flags, "--diagnostics=json", str(path)]
        sys.stdout, sys.stderr = out, err
        status = nova01.main()
    finally:
        sys.argv, sys.stdout, sys.stderr = argv, output, errors
    return status, out.getvalue(), err.getvalue()


def sample():
    with open("/proc/self/status") as status:
        kib = next(int(line.split()[1]) for line in status if line.startswith("VmRSS:"))
    return kib, len(os.listdir("/proc/self/fd"))


if __name__ == "__main__":
    cases, cycles = json.load(sys.stdin)
    for indices in cycles:
        for i in indices:
            print(json.dumps([i, *run(*cases[i])]))
        print(json.dumps(sample()), flush=True)
