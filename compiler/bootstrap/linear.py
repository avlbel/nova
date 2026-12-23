"""D135. Compare the released parser and the guarded lexer in pinned directories."""

from argparse import ArgumentParser
from hashlib import sha256
from itertools import chain, product
from pathlib import Path
from statistics import median
import sys
import tempfile

import audit_cli
import host_time as ht
import verify as v

BASE = "4283ce463f82423c4eddf3ce66ba9a92b35f13fc"
CHANGE = "314669d5d2518c42335328dab73eefd0e6be0b36"
KEYS = ("python", "guard")
ROUNDS = 64


def install(root):
    sys.path.insert(0, str(v.HERE.parent / "versus_c/llvm01"))
    import startup

    old, new = startup.files(BASE), startup.files(CHANGE)
    assert old.keys() == new.keys()
    assert [k for k in old if old[k] != new[k]] == ["syntax01.py"]
    for key, tree in zip(KEYS, (old, new), strict=True):
        folder = root / key
        for name, body in tree.items():
            dest = folder / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(body)
        yield folder / "nova01.py"


def sources():
    yield from ht.cases()
    yield (
        "escaped",
        "".join(f'fn quote{i}() {{ let msg = "a\\"b" }}\n' for i in range(1024)),
    )


def extended():
    yield from (s for _, s in v.corpus())
    yield from v.special()
    for n in range(129):
        for ch in ('"', '\\"', '"//', '\\\\"', 'x""', '\\"\\'):
            yield '"a' + "\\" * n + ch + '\\"' * n + "\r\n" + '"b\\""'
    yield from v.fuzz(100000, 2201)


def streams(root, length, index, shards):
    list(install(root))
    old, new = ht.parsers(root, KEYS).values()
    assert old('""').items == new('""').items

    # Partition by the first character, including a separate group for "".
    def short():
        if not index:
            yield ""
        for n in range(1, length + 1):
            for ch in v.ALPHABET[index::shards]:
                for tail in product(v.ALPHABET, repeat=n - 1):
                    yield ch + "".join(tail)

    inp, out = sha256(), sha256()
    count = 0
    for s in chain(short(), extended() if not index else ()):
        expected = old(s).items
        actual = new(s).items
        assert expected == actual, (s[:140], expected[:12], actual[:12])
        audit_cli.digest(inp, (s,))
        audit_cli.digest(out, (repr(actual),))
        count += 1
        if count % 1000000 == 0:
            print(count, flush=True)
    print("streams", count, inp.hexdigest(), out.hexdigest())


def quoted():
    for n in (0, 1, 2, 3, 7, 8, 15, 16, 63, 64, 127, 128):
        for j, tail in enumerate(
            (
                '"',
                '"//ignored',
                '\\"',
                '\\""',
                '\\"//z',
                '\\"\r\n"x"',
                '\\"Я\\"',
                '\\n\\"',
            )
        ):
            data = ('fn f() { let x = "a' + "\\" * n + tail + " }\nfn g() {}").encode()
            for mode in audit_cli.COMMANDS:
                for diag in (0, 1):
                    yield ("escape", n, j), data, mode, diag


def setup(root):
    for cli, rev in zip(install(root), (BASE, CHANGE), strict=True):
        ht.instrument(cli)
        yield cli.parent.name, rev


def report(path, small):
    results = ht.verify(path, small, variants=KEYS, inputs=sources, count=ROUNDS)
    for stage in ("hot", "cli"):
        for order in ("ab", "ba"):
            normal = []
            peaks = []
            for name in dict(sources()):

                def ratio(i):
                    return median(
                        results[stage, order, r, name, "guard"][i]
                        / results[stage, order, r, name, "python"][i]
                        for r in range(1 if small else ROUNDS)
                    )

                peaks.append(ratio(1))
                if name == "escaped":
                    escaped = ratio(0)
                elif name == "bad4096":
                    bad = ratio(0)
                elif not name.startswith("bad"):
                    normal.append(ratio(0))
            assert len(normal) == 7
            passes = (
                median(normal) <= 1.05
                and max(normal) <= 1.12
                and max(peaks) <= 1.10
                and bad <= (0.10 if stage == "hot" else 0.75)
                and escaped <= (1.25 if stage == "hot" else 1.12)
            )
            print(
                stage,
                order,
                "normal median, max, bad4096, escaped, peak max",
                *(
                    round(x, 4)
                    for x in (median(normal), max(normal), bad, escaped, max(peaks))
                ),
                "smoke" if small else passes,
            )


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--length", type=int)
    group.add_argument("--cli", action="store_true")
    group.add_argument("--mutate", action="store_true")
    group.add_argument("--quoted", action="store_true")
    group.add_argument("--match", type=Path)
    group.add_argument("--new", type=Path)
    p.add_argument("--small", action="store_true")
    p.add_argument("--index", type=int, default=0)
    p.add_argument("--shards", type=int, default=1)
    args = p.parse_args()
    assert 0 <= args.index < args.shards
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        if args.new or args.match:
            assert args.shards == 1
            if args.new:
                ht.run(
                    root,
                    args.new,
                    args.small,
                    1000,
                    setup=setup,
                    variants=KEYS,
                    inputs=sources,
                    count=ROUNDS,
                )
            report(args.match or args.new, args.small)
        elif args.length is not None:
            assert 0 <= args.length <= 7 and args.shards <= len(v.ALPHABET)
            streams(root, args.length, args.index, args.shards)
        else:
            audit_cli.audit(
                root,
                args.mutate,
                args.index,
                args.shards,
                0,
                None,
                list(install(root)),
                quoted() if args.quoted else None,
            )


if __name__ == "__main__":
    main()
