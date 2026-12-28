"""Experimental, reversible multi-file read. Use --plain to disable grouping."""
import argparse
from functools import lru_cache
import json
from pathlib import Path
import sys

if __package__:
    from . import pack
else:
    import pack


MAX_BYTES = 1 << 20
MAX_LINES = 16384
MAX_PATH = 4096
MAX_HEADER = 8 * (6 * MAX_PATH + 64)
KEYS = "abcdefgh"
NOTE = "@* для всех, @ab для a и b и т.д. Для каждого файла соедините его блоки по порядку.\n".encode()


def header(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= len(KEYS):
        raise ValueError("expected one to eight files")
    total = 0
    for row in rows:
        if not isinstance(row, list) or len(row) != 2:
            raise ValueError("bad file entry")
        name, size = row
        if (not isinstance(name, str) or not name or "\0" in name
                or len(name.encode()) > MAX_PATH):
            raise ValueError("bad file name")
        if type(size) is not int or size < 0:
            raise ValueError("bad byte length")
        total += size
    if total > MAX_BYTES:
        raise ValueError("read exceeds 1 MiB")
    return json.dumps(rows, separators=(",", ":"), ensure_ascii=True).encode() + b"\n"


def _full(keys, data):
    return b"\n".join(k.encode()+b"\n"+item for k, item in zip(keys, data, strict=True))


def _reply(files, *, group, count=None, align=False):
    if not isinstance(files, list) or not all(isinstance(p, tuple) and len(p) == 2
                                              and isinstance(p[1], bytes) for p in files):
        raise ValueError("expected (name, bytes) pairs")
    if align and len(files) != 2:
        raise ValueError("--align expects exactly two files")
    prefix = header([[name, len(data)] for name, data in files])
    keys = KEYS[:len(files)]
    data = [item for _, item in files]
    texts = dict(zip(keys, (item.decode() for item in data), strict=True))
    full = prefix + _full(keys, data)
    wire = full
    if group and len(files) > 1 and sum(s.count("\n") for s in texts.values()) <= MAX_LINES:
        choices = [pack.encode(texts)]
        if align:
            if __package__:
                from .anchors import blocks
            else:
                from anchors import blocks
            choices.append(blocks(texts["a"], texts["b"]))
        for choice in choices:
            if not choice:
                continue
            candidate = prefix + NOTE + choice.encode()
            if len(candidate) >= len(wire):
                continue
            if count is None or count(candidate.decode()) < count(wire.decode()):
                wire = candidate
    if decode(wire) != files:
        raise ValueError("reply failed round trip")
    return wire


def plain(files):
    return _reply(files, group=False)


def encode(files, count=None, *, align=False):
    return _reply(files, group=True, count=count, align=align)


def decode(wire):
    """Return pairs in request order. Never use received paths for file I/O."""
    if not isinstance(wire, bytes) or len(wire) > MAX_HEADER + MAX_BYTES + 32:
        raise ValueError("invalid wire size")
    meta, sep, body = wire.partition(b"\n")
    if len(meta) > MAX_HEADER or not sep:
        raise ValueError("missing header")
    try:
        rows = json.loads(meta.decode())
    except RecursionError as exc:
        raise ValueError("invalid header") from exc
    if header(rows) != meta + sep:
        raise ValueError("noncanonical header")
    keys = KEYS[:len(rows)]
    if body.startswith(NOTE):
        if len(body) >= sum(n+3 for _, n in rows)-1 or body.count(b"\n") > 2*MAX_LINES+1:
            raise ValueError("invalid block size")
        restored = pack.decode(keys, body[len(NOTE):].decode())
        data = [restored[k].encode() for k in keys]
        if sum(item.count(b"\n") for item in data) > MAX_LINES:
            raise ValueError("too many lines")
    else:
        pos, data = 0, []
        for key, (_, size) in zip(keys, rows, strict=True):
            label = (b"\n" if pos else b"") + key.encode() + b"\n"
            if not body.startswith(label, pos):
                raise ValueError("bad plain record")
            pos += len(label)
            data.append(body[pos:pos+size])
            pos += size
        if pos != len(body):
            raise ValueError("bad plain length")
        body.decode()
    if [len(item) for item in data] != [size for _, size in rows]:
        raise ValueError("length mismatch")
    return [(row[0], item) for row, item in zip(rows, data, strict=True)]


@lru_cache(maxsize=1)
def _encoder():
    try:
        import tiktoken
        return tiktoken.get_encoding("o200k_base")
    except Exception as exc:
        raise ValueError("--tokens requires tiktoken and o200k_base") from exc


def tokens(text):
    return len(_encoder().encode_ordinary(text))


def read(paths):
    if not 1 <= len(paths) <= len(KEYS):
        raise ValueError("expected one to eight paths")
    files = []
    left = MAX_BYTES
    for name in paths:
        path = Path(name)
        if not path.is_file():
            raise ValueError(f"not a regular file: {name!r}")
        with path.open("rb") as stream:
            data = stream.read(left+1)
        left -= len(data)
        if left < 0:
            raise ValueError("read exceeds 1 MiB")
        files.append((name, data))
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plain", action="store_true", help="return each file separately")
    mode.add_argument("--bytes", action="store_true", help="group if smaller in bytes (default)")
    mode.add_argument("--tokens", action="store_true", help="also require fewer o200k_base tokens")
    parser.add_argument("--align", action="store_true", help="align common lines of two files")
    parser.add_argument("paths", nargs="+")
    args = parser.parse_args()
    if args.align and args.plain:
        parser.error("--align cannot be combined with --plain")
    try:
        files = read(args.paths)
        wire = plain(files) if args.plain else encode(
            files, tokens if args.tokens else None, align=args.align)
        sys.stdout.buffer.write(wire)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"reader: {exc}\n")


if __name__ == "__main__":
    main()
