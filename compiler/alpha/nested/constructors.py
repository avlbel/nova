"""Only simple, pure member reads may bypass the whole-expression limit."""
from pathlib import Path
import json
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from audit import checked, expanded, limit
from exercise import build, digest, result, run
from projections import extra, PREFIX
from width import unit


def shape(types, values):
    return "struct Many {\n" + "".join(f"f{i}: {k}\n" for i, k in enumerate(types)) + (
        "}\nfn fill(p: Many) -> Many {\nvar q = p\nq = Many { " +
        ", ".join(f"f{i}: {values[i]}" for i in reversed(range(len(values)))) +
        " }\nreturn q\n}\n")


def overwrite(n=192):
    kinds = ["i32", "bool", "usize"]*(n//3)
    idx = [(i+3)%n for i in range(n)]
    src = shape(kinds, [f"q.f{i}" for i in idx])
    field = [(-i-1, i%2, i+1000)[i%3] for i in range(n)]
    main = ["int main(void) { S_Many input = {0};"]
    main.extend(f"input.f_f{i}={v};" for i, v in enumerate(field))
    main.append("S_Many v=fn_fill(input);")
    main.extend(f"if(v.f_f{i}!={field[j]}||input.f_f{i}!={field[i]})return 1;"
                for i, j in enumerate(idx))
    main.append("return 0;}")
    return src.encode(), ("\n".join(main)+"\n").encode()


def mixed():
    n = 160
    members = "".join(f"f{i}: usize\n" for i in range(n))
    cols = ("x", "y.a", "y.b", "z")
    labels = [cols[(i*3+1)%4] for i in range(n)]
    assignments = ", ".join(f"f{i}: p.{labels[i]}" for i in reversed(range(n)))
    src = ("struct Row { a: usize\nb: usize }\nstruct Both { x: usize\ny: Row\nz: usize }\n"
           "struct Many {\n" + members + "}\nfn fill(p: Both) -> Many {\n"
           "    let v = Many { " + assignments + " }\n    return v\n}\n")
    main = ["int main(void){ S_Many v=fn_fill((S_Both){7,{23,256},42});"]
    oracle = dict(zip(cols, [7,23,256,42]))
    main.extend(f"if(v.f_f{i}!={oracle[label]})return 1;" for i,label in enumerate(labels))
    main.append("return 0;}")
    return src.encode(), ("\n".join(main)+"\n").encode()


def accepted():
    for d, n in [(1,127), (1,128), (1,256), (2,85), (2,86), (2,256)]:
        raw = unit(d, n)
        record = "(S_Field){SIZE_MAX,true}" if d == 1 else "(S_Pair){{SIZE_MAX,true},{33,false}}"
        checks = "".join(f"if(v.f_f{i}!=SIZE_MAX)return 1;\n" for i in range(n))
        probe = "int main(void){S_Many v=fn_fill(" + record + ");\n" + checks + "return 0;}\n"
        yield f"d{d}-{n}", raw, probe.encode(), n*(d+1)+1 > 256
    yield "mixed", *mixed(), True
    yield "overwrite", *overwrite(), True


def refusals():
    yield "size-one", unit(1,257)
    yield "size-two", unit(2,257)
    for name, expr in [("literal","1"), ("call","get(p)"), ("index","xs[0]"), ("sum","p.n + 1"),
                       ("division","p.n / 0"), ("length","xs.len"), ("local","n"),
                       ("loan","take(&xs)"), ("text","s.byte_len")]:
        raw = unit(1,145).decode()
        raw = raw.replace("fn fill(p: Field)", "fn get(p: Field) -> usize { return p.n }\n"
                          "fn take(xs: &Array<usize>) -> usize { return xs.len }\n"
                          "fn fill(p: Field, xs: &Array<usize>, n: usize, s: String)")
        yield name, raw.replace("f131: p.n,", "f131: "+expr+",").encode()
    # Aggregate member and 127 scalar fields, 128 leaves.
    # Scalar fields have two projections to exceed the old threshold.
    members = "".join(f"f{i}: usize\n" for i in range(127))
    values = ", ".join(f"f{i}: p.a.n" for i in range(127))
    src = ("struct Leaf { n: usize }\nstruct Pair { a: Leaf }\nstruct Many {\n" + members +
           "last: Leaf }\nfn fill(p: Pair) -> Many { return Many { " + values + ", last: p.a } }\n")
    yield "aggregate", src.encode()


def refusal(kit, src):
    assert not run([kit/"check"], input=src)
    p = sp.run([kit/"emit", "--diagnostics=json"], input=src, capture_output=True, timeout=30)
    assert p.returncode == 2 and not p.stdout
    assert json.loads(p.stderr) == dict(code="B4_EMIT", reason="generation", pos=None, span=None)


def stack(root, raw):
    obj = root/"fill.o"
    run(["gcc", "-std=c11", "-O2", "-fno-inline", "-fstack-usage", "-x", "c",
         "-c", "-", "-o", obj], input=raw)
    rows = (root/"fill.su").read_text().splitlines()
    [line] = [r for r in rows if r.split("\t")[0].endswith(":fn_fill")]
    _, used, kind = line.split("\t")
    assert kind == "static"
    return int(used)


def exercise(root, cli, prior, kits):
    old = [s for _,s,_ in expanded()]
    old.extend((PREFIX+body+"\n").encode() for _,body,_,_ in extra())
    assert len(old) == 100
    for src in old:
        assert checked(prior,src) == checked(kits[0],src) == checked(kits[1],src)
    print("unchanged", len(old), flush=True)
    file = root/"unit.nova"
    exe = root/"test"
    for label, src, probe, new in accepted():
        file.write_bytes(src)
        plain = run([cli, "--library", "--emit-c", file])
        err, code = checked(kits[0], src)
        assert not err and checked(kits[1], src) == (None, code)
        if new:
            refusal(prior, src)
        else:
            assert checked(prior, src) == (None, code)
        sizes = [limit(k,src) for k in kits]
        assert len(set(sizes)) == 1
        for tag, unit_c in (("A3",plain),("candidate",code)):
            used = stack(root, unit_c)
            for cc in ("gcc","clang"):
                for san in (False,True):
                    main = probe.replace(b"int main(void) {", b"int main(void){")
                    assert main.count(b"int main(void){") == 1
                    main = main.replace(b"int main(void){", b"int main(int argc, char **argv){"
                                        b"if(argc!=2 || argv[1][0]!='A')return 17;")
                    build(exe, unit_c + main, cc, san, ["-fno-inline"])
                    result(exe, ["A"])
            print(label, tag, digest(src), digest(unit_c), len(unit_c), used, sizes[0], flush=True)
    for label, src in refusals():
        file.write_bytes(src)
        assert not run([cli, "--library", "--check", file])
        for k in (prior,*kits):
            refusal(k, src)
        print(label, "refused", digest(src), flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        raise SystemExit("python3 -BS constructors.py NOVA CHAIN_GCC WIDE_GCC WIDE_CLANG")
    cli, prior, *kits = (Path(p).absolute() for p in sys.argv[1:])
    with TemporaryDirectory() as work:
        exercise(Path(work), cli, prior, kits)
