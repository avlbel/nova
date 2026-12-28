"""Reproduce B4 checks, sharing of Nova decisions, and the historical corpus."""
from argparse import ArgumentParser
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
from check_split import HERE, TAGS, FILES, build, verify, verify_kit

TEXTS = (b"fn f(a:Array<i32>){}", b"fn f()->bool{return false && f()}", b"fn f()->usize{return 42}")
TRACE = (b"BA", b"BFA", b"BFA")


def refusal(code, reason, loc=True):
    obj = dict(code=code, reason=reason, pos="1:4" if loc else None, span=[3,4] if loc else None)
    return json.dumps(obj, separators=(",",":")).encode()+b"\n"


NORMAL = (refusal("B4_PROFILE","signature"),refusal("B4_CYCLE","recursive_call"),b"")
CHANGED = (refusal("B4_PROFILE","conditional_binding"),NORMAL[0],refusal("B4_EMIT","generation",False))


def replace(source, old, new):
    assert source.count(old)==1, old
    return source.replace(old,new)


def mutation(source, index):
    # Work on the Nova tail, before C generation.
    head, tail = source.split(b"fn profile_begin(")
    if index==0:
        line = b"    step = signatures(text, tokens, &codes, &slots, &heads, &fields, &mut types, n)"
        tail = replace(tail,line,line+b"\n    if step.status == 25 { return state(24, step.at) }")
    elif index==1:
        tail = replace(tail,b"state(26, step.at)",b"state(25, step.at)")
    else:
        assert index==2
        tail = replace(tail,b"    return true\n}",b"    return false\n}")
    return head+b"fn profile_begin("+tail


def probe(d, paths, expected=NORMAL, trace=False):
    for i,raw in enumerate(TEXTS):
        p = sp.run([d/"check"],input=raw,capture_output=True,timeout=10)
        before = TRACE[i] if trace else b""
        assert (p.returncode,p.stdout,p.stderr)==(2 if expected[i] else 0,b"",before+expected[i]),p
    p = sp.run([d/"check-series",*paths],capture_output=True,timeout=10)
    outputs = b"".join(err or b"0\n" for err in expected)
    assert (p.returncode,p.stdout,p.stderr)==(0,outputs,b"".join(TRACE) if trace else b""),p


def controls(root, kit, tag, work):
    d = root/tag/"b"
    paths = [work/f"test {i}" for i in range(len(TEXTS))]
    for path,raw in zip(paths,TEXTS,strict=True):
        path.write_bytes(raw)
    for variant in "ab":
        probe(root/tag/variant,paths)
    cc = tag.split("-")[1]
    src = (d/"check.nova").read_bytes()
    driver = (d/"native_check_driver.c").read_bytes()
    for i in range(4):
        folder = work/f"{tag}-{i}"
        shutil.copytree(d,folder)
        expected = list(NORMAL)
        if i==3:
            # One instrumented copy. Keep the three mutation drivers unchanged.
            traced = driver
            for line,mark in zip((b"S_Step step = fn_profile_begin(",b"step = fn_profile_finish(",
                                  b"int status = fn_profile_accept("),b"BFA",strict=True):
                traced = replace(traced,line,b"fputc(%d, stderr); "%mark+line)
            (folder/"native_check_driver.c").write_bytes(traced)
        else:
            body = sp.check_output([kit/"emit","--diagnostics=json"],input=mutation(src,i),timeout=30)
            assert body and body!=(d/"body.c").read_bytes()
            (folder/"lexer.c").write_bytes((kit/"prefix.h").read_bytes()+body)
            expected[i]=CHANGED[i]
        for app,flags in (("check",["native_check_driver.c"]),
                          ("check-series",["-DB4_LOCAL_SCRATCH","-DB4_BRIEF","series_check.c"])):
            sp.run([cc,"-std=c11","-pedantic-errors","-O0",*flags,"-o",app],
                   cwd=folder, check=True, timeout=90)
        probe(folder,paths,expected,i==3)
    probe(d,paths)
    print(tag,"begin, finish, accept and BA/BFA/BFA confirmed",flush=True)


def rebuild(root, kits, work):
    again = work/"new checks"
    again.mkdir()
    moved = work/"moved kits"
    moved.mkdir()
    for tag in TAGS:
        profile, cc = tag.split("-")
        kit = kits/tag
        manifest = verify_kit(kit)
        old = work/(tag+" old")
        sp.run(["bash","build_series_check.sh","--local","--brief","--cc",cc,kit,old],
               cwd=HERE, check=True, timeout=120)
        assert old.read_bytes()==(kit/"check-series").read_bytes()
        new = work/"split"
        sp.run(["bash","build_b4.sh","--profile",profile,"--cc",cc,"--seed",kit/"emit",
                "--with-series","--split-steps",new],cwd=HERE,check=True,timeout=300)
        new.rename(moved/tag)
        assert verify_kit(kit)==manifest
        for variant in "ab":
            verify(root/tag/variant,kit,variant)
        print(tag,"stock and relocated split ready",flush=True)
    stats = build(again,moved)
    for tag in TAGS:
        for variant in "ab":
            for name in FILES:
                assert (root/tag/variant/name).read_bytes()==(again/tag/variant/name).read_bytes(),(tag,name)
            print(tag,variant,stats[tag][variant]["check"],stats[tag][variant]["check-series"])


def project(root, kits, work):
    """Freeze project texts at the parent of the study. Also exercise live sources."""
    from hashlib import sha256
    base = "98da77062f48ee2bde0864f0296e8dcae849421b"
    listing = sp.check_output(["git","ls-tree","-r","-z","--name-only",base],
                              cwd=HERE.parents[1]).split(b"\0")
    src = {name.decode():sp.check_output(["git","cat-file","blob",base+":"+name.decode()],
                                          cwd=HERE.parents[1])
           for name in listing if name.endswith(b".nova")}
    assert len(src)==145
    for tag in TAGS[::2]:
        for variant in "ab":
            for name in ("check.nova","generator.nova"):
                src[f"{tag}/{variant}/{name}"]=(root/tag/variant/name).read_bytes()
    paths=[]
    digest=sha256()
    admitted=0
    for i,(name,raw) in enumerate(src.items()):
        path=work/str(i)
        path.write_bytes(raw)
        outputs=None
        for tag in TAGS:
            for d in (kits/tag,root/tag/"a",root/tag/"b"):
                p=sp.run([d/"check"],input=raw,capture_output=True,timeout=10)
                assert p.returncode in (0,2) and not p.stdout and bool(p.returncode)==bool(p.stderr)
                if outputs is None:
                    outputs=p.stderr or b"0\n"
                assert outputs==(p.stderr or b"0\n"),(name,tag,d)
        if i>=145:
            assert outputs==b"0\n",name
        admitted+=outputs==b"0\n"
        for data in (name.encode(),raw,outputs):
            digest.update(sha256(data).digest())
        paths.append((path,outputs))
    for k in range(0,len(paths),16):
        entries=paths[k:k+16]
        for tag in TAGS:
            for v in "ab":
                p=sp.run([root/tag/v/"check-series",*(x for x,_ in entries)],
                         capture_output=True,timeout=10)
                assert (p.returncode,p.stdout,p.stderr)==(0,b"".join(y for _,y in entries),b"")
    print("project",len(paths),admitted,digest.hexdigest())


def history(root,work):
    import emit_check, node_study, series_replay
    emit_check.program=node_study.measured_generator
    apps = [root/tag/v/"check-series" for v in "ab" for tag in TAGS]
    series_replay.replay(work,apps,brief=True)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("builds",type=Path)
    p.add_argument("kits",type=Path)
    p.add_argument("mode",choices=("project","history","controls","rebuild"))
    a=p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    root,kits = a.builds.resolve(),a.kits.resolve()
    with TemporaryDirectory() as temp:
        work=Path(temp)
        if a.mode=="history":
            history(root,work)
        elif a.mode=="project":
            project(root,kits,work)
        elif a.mode=="controls":
            for tag in TAGS:
                controls(root,kits/tag,tag,work)
        else:
            rebuild(root,kits,work)
