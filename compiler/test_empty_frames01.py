"""Empty-frame elision must preserve lane selection, backing stores and traps."""

import os
import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path

from nova01 import Compiler

WORK = (Path(__file__).parent / "versus_c/chains/work.nova").read_text()
PROBE = r"""
#include <assert.h>

#ifndef NOVA_STATIC_STACKS
static int fail_at, calls;
void *__real_mmap(void *,size_t,int,int,int,off_t);
void *__wrap_mmap(void *p,size_t n,int prot,int flags,int fd,off_t offset) {
    if (++calls==fail_at) return MAP_FAILED;
    return __real_mmap(p,n,prot,flags,fd,offset);
}
#endif

#define LANES (sizeof(lanes_Array_0_i32)/sizeof(NStack))
static size_t reserved(void) {
    size_t i=0;
    while (i<LANES && lanes_Array_0_i32[i].data) {
        assert(lanes_Array_0_i32[i].capacity==NOVA_LIMIT(int32_t));
        ++i;
    }
    for (size_t j=i;j<LANES;++j) assert(!lanes_Array_0_i32[j].data);
    return i;
}

static Array_0_i32 occupy(void) {
    Array_0_i32 a=open_Array_0_i32(NULL,"host");
    resize_frame(a.frame,1,"host");
    a.len=1;
    a.data[0]=42;
    return a;
}

static void exercise(Array_0_i32 *xs) {
    assert(reserved()==0);
    assert(fn_compact(xs)==45 && reserved()==2);
    assert(fn_split(xs)==45 && reserved()==6);
    assert(fn_compact(xs)==45 && reserved()==6);
#if ELIDE
    assert(entries==0);
#else
    assert(entries==10);
#endif
    // A real owner must use the exact same storage as the reservation.
    void *first=lanes_Array_0_i32[0].data;
    Array_0_i32 owner=occupy();
    assert(first==owner.data);
    assert(fn_split(&owner)==63 && reserved()==7);
    Array_0_i32 child=open_Array_0_i32(owner.frame.stack,"child");
    resize_frame(child.frame,1,"child");
    child.len=1;
    child.data[0]=5;
    assert(fn_split(&child)==26 && reserved()==7);
    assert(owner.data[0]==42 && child.data[0]==5);
    leave_frame(&child.frame);
    leave_frame(&owner.frame);
    // Repeatedly mix holes, short/long chains and new independent owners.
    Array_0_i32 live[8]={0};
    for (unsigned mask=0;mask<256;++mask) {
        for (size_t j=0;j<8;++j) live[j]=occupy();
        size_t used=0;
        for (size_t j=0;j<8;++j) {
            if (mask & (1u<<j)) ++used;
            else leave_frame(&live[j].frame);
        }
        size_t before=reserved();
        for (int repeat=0;repeat<3;++repeat) {
            assert(fn_compact(xs)==45);
            assert(fn_split(xs)==45);
            assert(fn_short(xs)==3);
        }
        assert(reserved()==(before>used+6?before:used+6));
        for (size_t j=0;j<8;++j) {
            if (!live[j].frame.stack) continue;
            assert(live[j].data[0]==42);
            assert(live[j].frame.stack->depth==1 && live[j].frame.stack->top==1);
            leave_frame(&live[j].frame);
        }
        for (size_t j=0;j<LANES;++j)
            assert(!lanes_Array_0_i32[j].depth && !lanes_Array_0_i32[j].top);
    }
    // Over-capacity inputs must replay. The actual filtered array can fit.
    int32_t big[33];
    for(size_t j=0;j<33;++j) big[j]=-1;
    Array_0_i32 a={.data=big,.len=33};
    assert(fn_split(&a)==0);
    assert(fn_split(xs)==45);
}

int main(int argc,char **argv) {
    assert(argc==3);
    int which=atoi(argv[1]), arg=atoi(argv[2]);
    int32_t data[]={-1,1,2};
    Array_0_i32 xs={.len=3,.data=data};
    if (!which) { exercise(&xs); return 0; }
    if (which==1) {
        assert(fn_split(&xs)==45);
        for(size_t j=0;j<LANES-(size_t)arg;++j) (void)occupy();
    }
#ifndef NOVA_STATIC_STACKS
    if (which==2) fail_at=arg;
    if (which==3) {
        assert(fn_split(&xs)==45 && calls==6);
        for (int j=0;j<4;++j) (void)occupy();
        fail_at=6+arg;
    }
    if (which==4) {
        fail_at=arg;
        data[0]=INT32_MAX;
        return fn_window(&xs);
    }
#endif
    if (which==5) {
        assert(fn_split(&xs)==45);
        int32_t values[33]={0};
        Array_0_i32 ys={.data=values,.len=33};
        return fn_split(&ys);
    }
    return fn_split(&xs);
}
"""


def compile_app(path, mode, static):
    c = Compiler(
        WORK,
        opt_ranges=True,
        loop_ir="auto",
        fuse_loops=mode != "staged",
        elide_frames=mode == "cached",
    )
    code = c.build(True)
    begin = "static inline NFrame enter_frame(NStack *s) {"
    assert code.count(begin) == 1
    code = code.replace(begin, "static unsigned entries;\n" + begin + " ++entries;")
    flags = [
        "-std=c11",
        "-O2",
        "-march=native",
        "-pedantic-errors",
        "-DNOVA_CAP=32",
        f"-DELIDE={int(mode == 'cached')}",
    ]
    if static:
        flags += ["-DNOVA_STATIC_STACKS", "-U__AVX2__"]
    else:
        flags += ["-Wl,--wrap=mmap"]
    if os.getenv("FUSION_SANITIZE"):
        flags += [
            "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all",
            "-no-pie",
        ]
    sp.run(
        ["cc", *flags, "-x", "c", "-", "-o", path],
        input=code + PROBE,
        text=True,
        check=True,
    )


class EmptyFrames(unittest.TestCase):
    def test_scope(self):
        for fuse, elide in [(False, True), (True, False), (True, True)]:
            c = Compiler(WORK, fuse_loops=fuse, elide_frames=elide)
            code = c.build(True)
            self.assertEqual("ready_Array_0_i32" in code, fuse and elide)
            if fuse and elide:
                self.assertEqual(c.info["split"]["fusion"]["empty_frames"], 6)
                self.assertNotIn("open_Array_0_i32", c.done["split"])
        standalone = Compiler(
            WORK[: WORK.index("fn short")], fuse_loops=True, elide_frames=True
        )
        self.assertNotIn("ready_Array_0_i32", standalone.build(True))

    def variants(self, static):
        sites = ["2:5", "13:5", "13:5", "2:5", "13:5", "2:5"]
        cases = [(1, j, site, "no free data stack") for j, site in enumerate(sites)]
        cases.append((5, 0, "6:21", "stack capacity"))
        if not static:
            why = "stack reservation failed"
            cases.extend((2, j + 1, site, why) for j, site in enumerate(sites))
            cases.extend((3, j + 1, site, why) for j, site in enumerate(sites[2:]))
            cases.extend([(4, 1, "13:5", why), (4, 2, "16:21", "overflow")])
        with tempfile.TemporaryDirectory() as d:
            for mode in ("staged", "frames", "cached"):
                app = Path(d) / mode
                compile_app(app, mode, static)
                sp.run([app, "0", "0"], check=True)
                for case, arg, site, reason in cases:
                    with self.subTest(mode=mode, case=case, arg=arg):
                        r = sp.run(
                            [app, str(case), str(arg)],
                            text=True,
                            capture_output=True,
                            check=False,
                        )
                        self.assertLess(r.returncode, 0)
                        self.assertEqual(r.stderr, f"{site}: Nova trap: {reason}\n")

    def test_static(self):
        self.variants(True)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux mmap backing")
    def test_reservations(self):
        self.variants(False)
