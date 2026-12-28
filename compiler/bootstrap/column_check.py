"""Private generator indentation. Compare emitted C before trusting any smaller input."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

from column_cost import HERE, MODES, CC, sources
from column_cases import rows, invalid
from unify_check import FLAG, invoke

SITE = re.compile(rb',"([0-9]+):([0-9]+)"\)')
SYMBOL = re.compile(rb'[-+*/%.\[\]]|\b(let|var|Array)\b')
LIMIT = 131072


def strip(src, keep=()):
    lines = src.split(b"\n")
    return b"\n".join(line if j in keep else line.lstrip(b" \t")
                      for j,line in enumerate(lines,1))


def stage(seed, src):
    with TemporaryDirectory() as work:
        d=Path(work)
        path=d/"generator.nova"
        path.write_bytes(src)
        cmd='source ./column_pack.sh; column_pack "$1" "$2" "$3"'
        p = sp.run(["bash","-euo","pipefail","-c",cmd,"test",seed,path,d/"out"],
                   cwd=HERE,capture_output=True,timeout=20)
        if p.returncode:
            assert not p.stdout
        else:
            assert not p.stderr and p.stdout and p.stdout==(d/"out/packed").read_bytes()
        return p.returncode,p.stdout,p.stderr


def positive(seed, src):
    lines = src.split(b"\n")
    naive = strip(src)
    simple = strip(src,{j for j,s in enumerate(lines,1) if SYMBOL.search(s)})
    changed = []
    orig = invoke(seed,src,FLAG)
    assert orig[0]==0
    for short in (naive,simple):
        result = invoke(seed,short,FLAG)
        assert not result[0]
        changed.append(orig!=result)
    probe = invoke(seed,naive,FLAG)[1]
    sites = [(int(r),int(c)) for r,c in SITE.findall(probe)]
    keep = {r for r,c in sites}
    code,packed,_ = stage(seed,src)
    assert code==0 and packed==strip(src,keep)
    assert invoke(seed,packed,FLAG)==orig
    def shift(match):
        i,j = map(int,match.groups())
        s = lines[i-1]
        width = len(s)-len(s.lstrip(b" \t"))
        return f',"{i}:{j+width}")'.encode()
    assert SITE.sub(shift,probe)==orig[1]
    return (len(src),len(naive),len(simple),len(packed),len(sites),len(keep),*changed)


def limits(seed):
    tiny = b"fn keep()->usize{return 1}\n"
    big = b" "*LIMIT+tiny
    assert invoke(seed,big,FLAG)[0]==2
    assert stage(seed,big) == (0,tiny,b"")
    # Only the restored line with an actual trap site determines acceptance.
    raw = b"fn add(x:usize)->usize {\n"+b" "*3+b"return x+1\n}\n"
    for size in (LIMIT-1,LIMIT,LIMIT+1):
        padded = raw.replace(b"   ",b" "*(size-len(raw)+3))
        assert len(padded)==size
        expected = invoke(seed,padded,FLAG)
        status,body,err = stage(seed,padded)
        if size<=LIMIT:
            assert status==expected[0]==0 and body==padded
            assert invoke(seed,body,FLAG)==expected
        else:
            assert status==expected[0]==2 and err==expected[2]
            assert json.loads(err)["reason"]=="size"
    for src in (b"",tiny[:-1],tiny.replace(b"\n",b"\r\n")):
        assert stage(seed,src)[0]!=0
    for no_seed in (Path("/bin/false"),Path("/bin/true")):
        assert stage(no_seed,tiny)[0]!=0


def controls(seed):
    diffs = []
    for name,src in rows():
        facts = positive(seed,src)
        print(name,*facts)
        if facts[-1]:
            diffs.append(name)
    assert "split-add" in diffs and "split-index" in diffs
    for name,src in invalid():
        report = invoke(seed,src,FLAG)
        naive = invoke(seed,strip(src),FLAG)
        packed = stage(seed,src)
        assert packed==naive and report[0]==naive[0]==2
        print(name,json.loads(report[2])["code"],"changed",report!=naive)
    limits(seed)
    print("limits ok")


def kit(root,profile,cc):
    path = root/(profile+"-"+cc)
    sp.run(["sha256sum","-c","--quiet","--strict","SHA256SUMS"],cwd=path,check=True)
    return path


def chain(kits, profile, cc, split, start, oracle, docs):
    initial = kit(kits,start,cc)
    ordinary = kit(kits,profile,cc)
    with TemporaryDirectory() as work:
        folder = Path(work)
        script = 'source ./variant_chain.sh; b4_stage_variant "$1" "$2" "$3/emit" "$4" "$3/prefix.h" 1 "$5" columns'
        sp.run(["bash","-euo","pipefail","-c",script,"chain",profile,cc,initial,folder,
                "split" if split else ""],cwd=HERE,check=True,timeout=240)
        assert (folder/"unaligned.nova").read_bytes()==docs
        packed = (folder/"generator.nova").read_bytes()
        new = folder/"kit"
        sp.run(["sha256sum","-c","--quiet","--strict","SHA256SUMS"],cwd=new,check=True)
        for name in ("check","check-series","prefix.h","c11.sh"):
            assert (new/name).read_bytes()==(ordinary/name).read_bytes()
        actual = sha256((new/"emit").read_bytes()).hexdigest()
        if split:
            for run in ("first","repeat"):
                builds = json.loads((HERE/"split-cost"/run/"builds.json").read_text())["builds"]
                assert builds[f"{profile}_{cc}_split"]["binary"][1]==actual
        else:
            for name in ("emit","SHA256SUMS"):
                assert (new/name).read_bytes()==(ordinary/name).read_bytes()
        last = 3 if profile=="owner" else 4
        for n in range(1,last+1):
            seed = initial/"emit" if n==1 else folder/f"step{n}"
            result = invoke(seed,docs,FLAG)
            assert result[0]==0 and result[1]==(folder/f"generator-{n}.c").read_bytes()
        for i in range(242):
            raw = (oracle/f"{i}.nova").read_bytes()
            prior = invoke(ordinary/"emit",raw,FLAG)
            assert prior[2]==(oracle/f"{i}.json").read_bytes()
            assert prior==invoke(new/"emit",raw,FLAG)
        print("chain",profile,cc,int(split),start,len(packed),actual,242,flush=True)
        return (sha256((new/"SHA256SUMS").read_bytes()).hexdigest(),packed)


def main(kits, chains):
    for profile in MODES:
        print("controls",profile)
        controls(kit(kits,profile,"gcc")/"emit")
    with TemporaryDirectory() as work:
        root=Path(work)
        oracle = root/"oracle"
        if chains:
            from fixed_diagnostics import prepare
            prepare(oracle)
        for profile,split in product(MODES,(False,True)):
            raw = sources(root/(profile+str(split)),profile,int(split)).read_bytes()
            facts = set()
            for cc in CC:
                manifests = set()
                for start in ("base",profile):
                    data = positive(kit(kits,start,cc)/"emit",raw)
                    print("module",profile,cc,int(split),start,*data,flush=True)
                    facts.add(data[3])
                    if chains:
                        manifests.add(chain(kits,profile,cc,split,start,oracle,raw))
                if chains:
                    assert len(manifests)==1
            assert len(facts)==1


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kits",type=Path)
    parser.add_argument("--chains",action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    main(args.kits.resolve(), args.chains)
