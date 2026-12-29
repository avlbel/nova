"""Локальная проверка чувствительности драйвера только на копии C примера scores."""
from pathlib import Path
import re
import sys
import subprocess as sp
from tempfile import TemporaryDirectory
from collections import Counter
import array_exec as e

if not __debug__ or len(sys.argv)!=2:
    raise SystemExit("use python3 -BS array_controls.py KIT")

cases = list(e.resize_check.cases(128))
seen = Counter()
for c in cases[18:]:
    rows = c.source.split("    var a=Array<usize>()\n",1)[1].splitlines()
    assert len(rows)==66
    for i in range(32):
        row = rows[2*i].strip()
        assert rows[2*i+1].startswith("    if a.len!=")
        m = re.match(r"if perform\(&mut a,(\d),",row)
        if m:
            op = ("push","remove","truncate","copy")[int(m[1])]
            seen[("helper",op)] += 1
        else:
            assert row.startswith(("a.","a["))
            seen[("direct","assign" if "[" in row else row[2:row.index("(")])] += 1
assert sum(seen.values()) == 4096
print("operations",dict(sorted(seen.items())))
with TemporaryDirectory() as work:
    root = Path(work)
    code = next(e.sources(Path(sys.argv[1]).resolve(),root,next(e.examples()).source))[1]
    lost = code.replace(b"leave_frame(&owner.frame);", b"(void)0;",1)
    assert lost!=code
    shift,n = re.subn(rb"^memmove\(.*?;$",b"(void)0;",code,flags=re.M)
    assert n==1
    for static in (False,True):
        for label, src, want in (("normal",code,0), ("lost release",lost,101), ("lost shift",shift,1)):
            app = e.build(root,"gcc",3,static,False,e.unit(src,e.REPEAT))
            p = sp.run([app],capture_output=True,timeout=10)
            assert (p.returncode,p.stdout,p.stderr)==(want,b"",b"")
            print("scores", "static" if static else "mmap", label, p.returncode)
