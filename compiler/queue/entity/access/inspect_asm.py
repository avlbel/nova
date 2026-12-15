"""Count static direct helper call sites inside fn_run on x86-64."""
import csv
import re
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from access import emit

rows = csv.writer(sys.stdout, lineterminator="\n")
rows.writerow(["link", "mode", "trial", "has", "read", "all_zz"])
with tempfile.TemporaryDirectory() as d:
    lib = Path(d)/"q.so"
    for link in ("shared", "local"):
        for t in (1, 2):
            for mode in ("old", "inline", "allinline", "twice", "once", "fields", "opt"):
                extra = ["-fno-semantic-interposition"] if link == "local" else []
                sp.run(["cc", "-std=c11", "-O3", "-march=native", "-fPIC",
                        *extra, "-x", "c", "-", "-shared", "-o", lib],
                       input=emit(t, mode), text=True, check=True)
                asm = sp.check_output(["objdump", "-d", "--disassemble=fn_run", lib],
                                      text=True)
                calls = re.findall(r"call\s+[0-9a-f]+ <fn_zz(\w+)", asm)
                rows.writerow([link, mode, t, calls.count("Has"), calls.count("Read"), len(calls)])
