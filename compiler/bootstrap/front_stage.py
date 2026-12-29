"""Private B4 probe. Build the production and prefix guards from the same trusted seed."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from dual_check import matrices, DATA, TAGS
from dual_order import digest
from dual_stage import HERE, baseline
from loan_kits import manifest

TRACE = """    for (size_t j = 0; j < answers.len; ++j) {
        S_Projection p = answers.data[j];
        if (p.f_kind != 15) continue;
        assert(p.f_detail == 0 && p.f_at < tokens.len);
        printf("%zu %zu %zu\\n", j, tokens.data[p.f_at].f_start, tokens.data[p.f_at].f_end);
    }
"""
CHAIN = """set -eu
source ./variant_chain.sh
b4_stage_variant "$1" "$2" "$3" "$4" "" 1 "" "" "" on
"""


def stage(folder):
    root = baseline(folder)
    collector = root/"owner_sources.sh"
    text = (HERE/collector.name).read_text()
    for before, after in (
            ("var ordered = false", "var bound: usize = 0"),
            ("ordered = receiver_order(&targets)", "bound = first_forward(&targets)"),
            ("if ordered { row.at", "if head.end <= bound { row.at")):
        assert text.count(before)==1
        text = text.replace(before,after)
    collector.write_text(text)
    shutil.copyfile(Path(__file__).with_name("first_forward.nova"), root/"owner_order.nova")
    return root


def instrument(build, dest, cc):
    src = (build/"native_check_driver.c").read_text()
    anchor = "    int status = fn_profile_accept"
    assert src.count(anchor) == 1
    (build/"trace.c").write_text(src.replace(anchor, TRACE+anchor))
    sp.run([cc,"-std=c11","-O2","-pedantic-errors","trace.c","-o",(dest.parent/(dest.name+"-trace"))],
           cwd=build,check=True,timeout=60)


def build(root, out, seed, tag, ref=None):
    profile, cc = tag.split("-")
    dest = out/tag
    with TemporaryDirectory() as work:
        path = Path(work)
        sp.run(["bash","-c",CHAIN,"prefix",profile,cc,seed,path],cwd=root,check=True,timeout=300)
        shutil.copytree(path/"kit",dest)
        files = manifest(dest)
        if ref is not None:
            assert files == {k:ref[k][1] for k in files}, tag
        for name in ("generator.nova","check.nova"):
            assert 0 < (path/name).stat().st_size <= 131072
        instrument(path, dest, cc)
        return tag, files["check"], files["emit"]


def issue(seed, out, mode, jobs):
    ref = matrices(DATA)[1]["B"]
    assert digest(seed.read_bytes()) == ref["owner-gcc"]["e0c0p0"]["emit"][1]
    out.mkdir()
    with TemporaryDirectory() as tmp:
        root = HERE if mode=="stock" else stage(Path(tmp)/"source")
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = [pool.submit(build,root,out,seed,tag,
                                   ref[tag]["e0c0p0"] if mode=="stock" else None) for tag in TAGS]
            for f in futures:
                print(*f.result(),flush=True)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("seed",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("mode",choices=("stock","prefix"))
    p.add_argument("--jobs",type=int,default=1,choices=range(1,5))
    opt = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    issue(opt.seed.resolve(), opt.out.resolve(), opt.mode,opt.jobs)
