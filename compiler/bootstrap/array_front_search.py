"""Reproduce the separate exploratory search for false array-method admissions."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import subprocess as sp
from tempfile import TemporaryDirectory

from array_front import Compiler, HELPERS, OWNER, PARAMS, SITES


ATOMS = (
    "x.len", "y.len", "z.len", "n", "i", "0", "1", "true", "false", "18446744073709551615",
    "change(&mut x)", "change((&mut (y)))", "read(&x)", "x[0]",
    "y[z[n]]", "read(&(z))", "pick(n>0)", "get(&x,y[n])", "zero()",
    "x", "y", "x.#(0)", "y.#(1)", "y.#(n)(0)", "x[false]", "x.foo",
    "get(&x,change(&mut x))", "take(&mut y, (y).len)", "get(&z,n)",
    "y[change(&mut y)]", "take(&mut y, y[change(&mut x)])", "take(&mut y,y.len)",
    "take(&mut y,z.len)", "get(&x,read(&x))", "change(&mut z)",
)
UNARY = (
    "({})", "read({})", "x[{}]", "y[{}]", "take(&mut y,{})", "take(&mut z,{})",
    "get(&x,{})", "get(&y,{})", "pick({}>0)", "pick(false && {}==0)",
    "(({}))", "pick({})", "-({})", "((x))[({})]", "y.#({})",
)
BINARY = (
    "{}+{}", "({})+({})", "pick(({})==({}))", "get(&x,({})+({}))",
    "take(&mut y,({})+({}))", "({})[{}]", "({})({})", "z[{}]+{}",
)
# Sample the plain statement twice as often as any one parenthesized form.
FORMS = (
    "x.#({})", "x.#({})", "(x).#({})", "(x.#)({})", "((x.#({})))", "x.#({})(0)",
    "x.#({})[0]=1", "x.#(0)({})", "let p=x.#({})",
)


def programs():
    rng = Random(28221)

    def argument(depth):
        if depth == 0 or rng.random() < 0.45:
            return rng.choice(ATOMS)
        if rng.random() < 0.7:
            return rng.choice(UNARY).format(argument(depth - 1))
        return rng.choice(BINARY).format(argument(depth - 1), argument(depth - 1))

    for _ in range(12000):
        body = rng.choice(FORMS).format(argument(4)).replace("#", rng.choice(("remove", "truncate")))
        params = PARAMS
        if rng.random() >= 0.5:
            params = PARAMS.split(",", 1)[1]
            body = OWNER + body
        yield (HELPERS + "fn test(" + params + "){\n" + body + "\n}").encode()


def search(kit, root):
    rows = list(dict.fromkeys(programs()))
    counts = Counter()
    digest = sha256()
    for start in range(0, len(rows), 16):
        batch = rows[start:start + 16]
        paths = [root / f"{j}.nova" for j in range(len(batch))]
        for path, raw in zip(paths, batch, strict=True):
            path.write_bytes(raw)
        p = sp.run([kit / "check-series", *paths], capture_output=True, check=True, timeout=30)
        assert not p.stderr
        for raw, line in zip(batch, p.stdout.splitlines(keepends=True), strict=True):
            assert line.endswith(b"\n")
            body = b""
            if line == b"0\n":
                python_c = Compiler(raw.decode()).build(library=True).encode()
                emit = sp.run([kit / "emit", "--diagnostics=json"], input=raw,
                              capture_output=True, timeout=15)
                body = emit.stdout
                assert (emit.returncode, emit.stderr) == (0, b""), (raw, emit)
                sites = SITES.findall(python_c)
                assert sites and SITES.findall(body) == sites, (raw, sites, body)
                counts["ok"] += 1
            else:
                counts[json.loads(line)["code"]] += 1
            for data in (raw, line, body):
                digest.update(sha256(data).digest())
    print("seed 28221, 12000 draws, unique", len(rows), dict(counts))
    print("source, check-series, admitted C", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    args = ArgumentParser()
    args.add_argument("kit_b", type=Path)
    options = args.parse_args()
    with TemporaryDirectory() as work:
        search(options.kit_b, Path(work))
