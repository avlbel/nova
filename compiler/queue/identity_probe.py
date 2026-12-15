"""Measure resident pages and deliberately violate the identity premise."""
import csv
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from identity import SIZES, specialize
from layout_probe import PROBE
from layouts import CC, HERE, build

# Share the mincore measurement and replace the layout-specific negative tests.
PREFIX, sep, _ = PROBE.partition('    if (!strcmp(argv[1], "owner"))')
if not sep:
    raise ValueError("review memory probe")
CHECKS = PREFIX.replace("CELL", "sizeof(Slot_Store_0_Job)") + r"""
    if (!strcmp(argv[1],"wide")) return fn_run((size_t)UINT32_MAX+1, 0, 1);
    Store_0_Job s = open_Store_0_Job(NULL, 1, "probe");
    if (has_Store_0_Job(&s, (NLink){0})) return 1;
    S_Job job = {.f_id=1};
    NLink h = create_Store_0_Job(&s, job, "probe");
    if (!has_Store_0_Job(&s,h) || !delete_Store_0_Job(&s,h)) return 2;
    if (has_Store_0_Job(&s,h) || delete_Store_0_Job(&s,h) || has_Store_0_Job(&s,(NLink){0})) return 3;
    EXHAUST
    if (!strcmp(argv[1],"valid")) job.f_id = UINT32_MAX;
    NLink newer = create_Store_0_Job(&s, job, "probe");
    if (!has_Store_0_Job(&s,newer)) return 4;
    if (CHECK_OWNER) {
        Store_0_Job other = s;
        other.owner = fresh("probe");
        if (has_Store_0_Job(&other,newer)) return 5;
    }
    printf("%d\n", (int)has_Store_0_Job(&s,h));
    return 0;
}
"""


def main(d):
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("kernel mode width link cell store_bytes bookmark_bytes revived_if_reused".split())
    for name in ("bind1", "bind2"):
        build(HERE / f"entity/access/{name}.nova", d, compact=False)
        original = (d / "q.c").read_text()
        for mode in (*SIZES, "separate"):
            code = specialize(name, original, mode)
            local = mode in ("local8", "compact", "separate")
            uses_id = mode in ("identity", "sentinel", "both", "compact")
            exe = d / "probe"
            exhaust = 'if (!strcmp(argv[1],"exhaust")) s.data[0].generation = UINT32_MAX;'
            probe = CHECKS.replace("EXHAUST", "" if uses_id else exhaust)
            sp.run(CC + ["-x", "c", "-", "-o", exe], text=True, check=True,
                   input=code + probe.replace("CHECK_OWNER", str(int(not local))))
            valid = int(sp.check_output([exe, "valid"]))
            reused = int(sp.check_output([exe, "reuse"]))
            if valid or reused != int(uses_id):
                raise ValueError((mode, valid, reused))
            if uses_id or mode == "separate":
                p = sp.run([exe, "wide"], cwd=d, capture_output=True, timeout=3)
                if not p.returncode or b"outside specialization" not in p.stderr:
                    raise ValueError("expected rejection")
            if not uses_id:
                p = sp.run([exe, "exhaust"], cwd=d, capture_output=True)
                if not p.returncode or b"store generation exhausted" not in p.stderr:
                    raise ValueError("generation wraparound")
            for width in (4096, 16384):
                sizes = sp.check_output([exe, str(width)], text=True).split()
                out.writerow([name, mode, width, *sizes, reused])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(tmp))
