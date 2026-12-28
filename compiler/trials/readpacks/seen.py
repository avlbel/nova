"""Private paired-read trial. The caller retains the first snapshot and its digest."""
import argparse
from hashlib import sha256
import re
import sys

if __package__:
    from . import reader, rcs_packet as rcs
else:
    import reader
    import rcs_packet as rcs


HASH = re.compile(r"[0-9a-f]{64}")
HEADER = re.compile(rb"(SNAP|FULL|STALE|RCS) (0|[1-9][0-9]{0,6}) ([0-9a-f]{64})")
MAX_HEADER = 6 + 7 + 1 + 64 + 1


def digest(data):
    return sha256(data).hexdigest()


def validate(data):
    if not isinstance(data, bytes) or len(data) > reader.MAX_BYTES:
        raise ValueError("invalid input size")
    data.decode()


def wire(mode, data, body):
    return f"{mode} {len(data)} {digest(data)}\n".encode() + body


def snapshot(data):
    validate(data)
    return wire("SNAP", data, data)


def decode(wire, old=None, seen=None):
    """For a delta, supply both the exact cached bytes and the digest from the request."""
    if not isinstance(wire, bytes) or len(wire) > MAX_HEADER + reader.MAX_BYTES:
        raise ValueError("invalid reply size")
    head, sep, body = wire.partition(b"\n")
    match = HEADER.fullmatch(head)
    if not sep or not match:
        raise ValueError("invalid reply header")
    mode, raw_size, checksum = match.groups()
    size = int(raw_size)
    if size > reader.MAX_BYTES:
        raise ValueError("oversized result")
    if mode == b"RCS":
        validate(old)
        if not isinstance(seen, str) or seen != digest(old):
            raise ValueError("wrong cached base")
        if len(old) + size > reader.MAX_BYTES or not body.startswith(rcs.NOTE) or len(body) > size:
            raise ValueError("invalid delta")
        data = rcs._restore(old, body[len(rcs.NOTE):], size)
    else:
        data = body
        validate(data)
    if len(data) != size or digest(data).encode() != checksum:
        raise ValueError("wrong result length or digest")
    return data


def reply(seen, old, new):
    """Use only the bytes read at the sender. Never apply a script across a stale base."""
    if not isinstance(seen, str) or not HASH.fullmatch(seen):
        raise ValueError("expected the lowercase SHA-256 digest of the cached file")
    validate(old)
    validate(new)
    if len(old) + len(new) > reader.MAX_BYTES:
        raise ValueError("pair exceeds 1 MiB")
    if digest(old) != seen:
        result = wire("STALE", new, new)
    else:
        result = wire("FULL", new, new)
        if old.count(b"\n") + new.count(b"\n") <= reader.MAX_LINES:
            delta = wire("RCS", new, rcs.NOTE + rcs._diff(old, new))
            # RCS has a one-byte shorter header than FULL.
            if len(delta) < len(result):
                result = delta
    if decode(result, old, seen) != new:
        raise ValueError("reply failed round trip")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--snapshot", action="store_true")
    mode.add_argument("--seen")
    parser.add_argument("paths", nargs="+")
    args = parser.parse_args()
    if len(args.paths) != (1 if args.snapshot else 2):
        parser.error("expected a single snapshot path or two paths for --seen")
    try:
        files = reader.read(args.paths)
        reader.header([[name, len(data)] for name, data in files])
        data = [item for name, item in files]
        result = snapshot(*data) if args.snapshot else reply(args.seen, *data)
        sys.stdout.buffer.write(result)
    except (OSError, ValueError) as err:
        parser.exit(1, f"seen: {err}\n")


if __name__ == "__main__":
    main()
