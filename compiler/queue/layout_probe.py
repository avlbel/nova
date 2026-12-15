"""Linux page residency and negative controls for layouts.py."""
import csv
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from layouts import CC, HERE, MODES, build, layout

PROBE = r"""
#include <unistd.h>
#include <string.h>
static size_t resident(NStack s, size_t width) {
    long page = sysconf(_SC_PAGESIZE);
    size_t bytes = s.capacity * width;
    unsigned char *p = calloc((bytes + page - 1)/page, 1);
    check(p && !mincore(s.data, bytes, p), "mincore", "probe");
    size_t n = 0;
    for (size_t j=0; j<bytes; j+=page) n += p[j/page] & 1;
    free(p);
    return n*page;
}
int main(int argc, char **argv) {
    if (argc != 2) return 1;
    if (argv[1][0] >= '0' && argv[1][0] <= '9') {
        size_t width = atoi(argv[1]);
        size_t hash = fn_run(500000, 617, width);
        printf("%zu %zu %zu %zu\n", sizeof(NLink), CELL,
               resident(lanes_Store_0_Job[0], sizeof(Slot_Store_0_Job)),
               resident(lanes_Array_ref_0_Job[0], sizeof(NLink)));
        return hash >= 1000000007;
    }
    if (!strcmp(argv[1], "owner")) serial = 65535;
    Store_0_Job s = open_Store_0_Job(NULL, 1, "probe");
    S_Job job = {.f_id=1};
    NLink h = create_Store_0_Job(&s, job, "probe");
    if (has_Store_0_Job(&s, (NLink){0})) return 2;
    if (!delete_Store_0_Job(&s,h)) return 3;
    if (!strcmp(argv[1], "generation")) GENERATION = MAXGEN;
    NLink fresh_h = create_Store_0_Job(&s, job, "probe");
    if (has_Store_0_Job(&s,h) || delete_Store_0_Job(&s,h) ||
        !has_Store_0_Job(&s,fresh_h)) return 4;
    if (!strcmp(argv[1], "foreign")) {
        Store_0_Job other = s;
        other.owner = fresh("probe");
        if (has_Store_0_Job(&other,fresh_h) || delete_Store_0_Job(&other,fresh_h)) return 5;
    }
    return 0;
}
"""


def run(d):
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("kernel mode width link_bytes cell_bytes store_resident bookmark_resident".split())
    for name in ("bind1", "bind2"):
        build(HERE / f"entity/access/{name}.nova", d, compact=False)
        original = (d / "q.c").read_text()
        for m in MODES[:-1]:
            code = layout(name, original, m)
            local = m.startswith("local")
            probe = PROBE.replace("MAXGEN", "262143" if m == "local4" else "UINT32_MAX")
            probe = probe.replace("GENERATION", "s.generation[0]" if m == "soa"
                                  else "s.data[0].generation")
            probe = probe.replace("CELL", "2*sizeof(size_t)+3*sizeof(NLink)+sizeof(uint32_t)+sizeof(bool)"
                                  if m == "soa" else "sizeof(Slot_Store_0_Job)")
            exe = d / "probe"
            sp.run(CC + ["-x", "c", "-", "-o", exe], input=code+probe, text=True, check=True)
            sp.run([exe, "stale" if local else "foreign"], check=True)
            traps = {"generation": "store generation exhausted"}
            if m == "packed":
                traps.update({"owner": "packed limit", "65537": "packed limit"})
            if m == "local4":
                traps["16385"] = "local limit"
            for arg, reason in traps.items():
                p = sp.run([exe, arg], cwd=d, capture_output=True, text=True)
                if p.returncode == 0 or reason not in p.stderr:
                    raise ValueError((m, arg, p.stderr))
            for w in (32, 4096, 16384):
                out.writerow([name, m, w, *sp.check_output([exe, str(w)], text=True).split()])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
