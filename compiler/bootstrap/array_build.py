"""Private B4 kits, using a seed and an isolated PATH. Keep kits outside the tree."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from check_install import options
from native_time import stamp
from series_install import HERE, TAGS, TOOLS, contents


def build(kit, staged, root, env, tag, *, installed_shrink=None):
    """None uses the historical private build. A boolean selects an installed profile."""
    profile, cc = tag.split("-")
    seed = kit/("base-"+cc)/"emit"
    dest = root/tag
    baseline = contents(kit/tag)
    assert "check-series" in baseline
    items = {}
    refs = {}
    for emit, check, pack in product((False,True),repeat=3):
        flags = options(emit, True, pack, check)
        name = f"e{int(emit)}c{int(check)}p{int(pack)}"
        out = root/(tag+"-"+name) if flags!=["--with-series"] else dest
        # In the original experiment the unpacked variant seeds the packed one.
        old = root/(tag+"-"+name[:-1]+"0") if (emit or check) else dest
        start = old/"emit" if pack else seed
        if installed_shrink is not None:
            start = kit/tag/"emit"
            if installed_shrink:
                flags.append("--array-shrink")
        cmd = ["bash","build_b4.sh","--cc",cc,"--profile",profile,
               *flags,"--seed",start,out]
        p = sp.run(cmd,env=env,cwd=staged,capture_output=True,timeout=420)
        assert not p.returncode and not p.stdout and not p.stderr,(cmd,p)
        actual = contents(out)
        assert set(actual)==set(baseline)
        for key,(digest,mode) in actual.items():
            assert mode==baseline[key][1]
            if key in ("prefix.h","c11.sh"):
                assert digest==baseline[key][0]
            if key=="SHA256SUMS":
                continue
            # Only the selected phase may affect its executable.
            split = emit if key=="emit" else check
            assert digest==refs.setdefault((key,split),digest)
        data = {n:stamp((out/n).read_bytes()) for n in actual}
        with TemporaryDirectory() as temp:
            folder=Path(temp)
            # Obtain both self-inputs again, without relying on the installer's private directory.
            script = r"""
source "./$1_sources.sh"
"$1_sources" "$2"
if [[ $7 == 1 ]]; then
    source ./array_sources.sh
    array_sources "$2" "$1"
fi
if [[ $3 == 1 ]]; then source ./split_sources.sh; split_sources "$2"; fi
if [[ $4 == 1 ]]; then source ./check_split_sources.sh; check_split_sources "$2"; fi
if [[ $5 == 1 ]]; then
    source ./column_pack.sh
    mv "$2/generator.nova" "$2/full.nova"
    column_pack "$6" "$2/full.nova" "$2/cols" > "$2/generator.nova"
fi
"""
            sp.run(["bash","-euc",script,"sources",profile,folder,str(int(emit)),
                    str(int(check)),str(int(pack)),out/"emit",str(int(installed_shrink is not False))],
                   cwd=staged,env=env,check=True,timeout=60)
            for module in ("check","generator"):
                raw=(folder/(module+".nova")).read_bytes()
                assert len(raw)<=131072
                data[module+".nova"]=stamp(raw)
                answer=sp.run([out/"check"],input=raw,capture_output=True,timeout=30)
                assert (answer.returncode,answer.stdout,answer.stderr)==(0,b"",b"")
                body=sp.check_output([out/"emit","--diagnostics=json"],input=raw,timeout=30)
                assert body
                data[module+".c"]=stamp(body)
                for suffix in (".c",".nova"):
                    key=module+suffix
                    split=emit if module=="generator" else check
                    packed=pack and key=="generator.nova"
                    assert data[key]==refs.setdefault((key,split,packed),data[key])
        items[name]=data
    for cmd in ("emit","check","check-series"):
        assert refs[cmd,False]!=refs[cmd,True]
    return items


def run(kits, root, jobs):
    root.mkdir()
    with TemporaryDirectory() as temp:
        tmp=Path(temp)
        tools=tmp/"bin"
        tools.mkdir()
        for name in TOOLS.split():
            (tools/name).symlink_to(shutil.which(name))
        env=dict(PATH=str(tools),LC_ALL="C")
        staged=tmp/"private tree"
        sp.run(["bash","stage_array.sh",staged],cwd=HERE,env=env,check=True)
        with ThreadPoolExecutor(jobs) as pool:
            result=dict(zip(TAGS,pool.map(lambda tag:build(kits,staged/"bootstrap",root,env,tag),TAGS),strict=True))
    for tag in TAGS[::2]:
        alt=tag.replace("gcc","clang")
        for key,data in result[tag].items():
            for n in data:
                if n.endswith((".nova",".c")):
                    assert data[n]==result[alt][key][n]
    assert not list(root.glob(".nova-b4.*"))
    print(json.dumps(result,sort_keys=True,indent=2))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("kits",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--jobs",type=int,choices=(1,2,3,4),default=1)
    args=p.parse_args()
    if not __debug__:
        p.error("use Python without -O")
    run(args.kits.resolve(),args.out.resolve(),args.jobs)
