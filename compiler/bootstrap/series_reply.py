"""Lossless B4 response projection for a trusted, ordered list of paths."""

import subprocess as sp

from series_replay import encoded, expand, HERE

BASE = "e63c615d7bbb6ab48e0c6b1ee46f5cc7e0c25a64"


def project(rows):
    data = bytearray()
    for code, err in rows:
        if code == 2:
            data.extend(err)
        else:
            assert code in (0, 1) and not err
            data.extend(b"1\n" if code else b"0\n")
    return bytes(data)


def negatives():
    clean = b'{"code":"B4_INPUT","reason":"size","pos":null,"span":null}\n'
    assert expand(clean, 1, 0) == encoded(2, clean)
    bad = [(b"", 1, 0), (b"0", 1, 0), (b"0\n", 2, 0), (b"0\n0\n", 1, 0), (b"2\n", 1, 0),
           (b"0\n", 1, 1), (b"1\n", 1, 0), (b"0\n", 1, 2), (b"false\n", 1, 0),
           (b"0\n" * 17, 17, 0), (clean[:-3] + b"\n", 1, 0), (b"{}\n", 1, 0),
           (clean.replace(b'"span":null', b'"span":[0,1]'), 1, 0),
           (clean.replace(b'"pos":null', b'"pos":null,"pos":null'), 1, 0)]
    for args in bad:
        try:
            expand(*args)
        except ValueError:
            continue
        raise AssertionError(args)
    return len(bad)


def corpus(root):
    git = ["git", "-C", HERE.parents[1]]
    names = sp.check_output([*git, "ls-tree", "-rz", "--name-only", BASE]).decode().split("\0")
    selected = [name for name in names if name.endswith(".nova")]
    assert len(selected) == 141
    for name in selected:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(sp.check_output([*git, "show", BASE + ":" + name]))
    return selected
