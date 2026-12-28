"""Reversible two-file RCS experiment. GNU diff is used only when encoding."""
from io import BytesIO
import json
from pathlib import Path
import re
import selectors
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

if __package__:
    from . import reader
else:
    import reader


NOTE = ("RCS. Старый файл, LF, команды по старым строкам с 1. "
        "dN K удаляет K с N, aN K вставляет следующие K после N (0 — начало).\n").encode()
COMMAND = re.compile(rb"([ad])(0|[1-9][0-9]{0,4}) ([1-9][0-9]{0,4})\n")
# Each command consumes at least one original or inserted line. Each file
# may have one extra line without LF. No line number needs over five digits.
MAX_COMMAND = len(b"d16385 16385\n")
MAX_OVERHEAD = MAX_COMMAND * (reader.MAX_LINES + 2)
MAX_WIRE = reader.MAX_HEADER + len(NOTE) + reader.MAX_BYTES + 1 + MAX_OVERHEAD
DIFF_TIMEOUT = 2.0


def _diff(old, new):
    """Compare immutable snapshots. Bound the pipe even on a broken diff."""
    limit = len(new) + MAX_OVERHEAD
    with TemporaryDirectory() as work:
        (Path(work) / "a").write_bytes(old)
        (Path(work) / "b").write_bytes(new)
        with subprocess.Popen(
            ["diff", "-a", "-n", "--", "a", "b"], cwd=work, env={"LC_ALL": "C"},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            bufsize=0,
        ) as proc, selectors.DefaultSelector() as pipes:
            end = monotonic() + DIFF_TIMEOUT
            data = bytearray()
            try:
                pipes.register(proc.stdout, selectors.EVENT_READ)
                pipes.register(proc.stderr, selectors.EVENT_READ)
                while pipes.get_map():
                    left = end - monotonic()
                    if left <= 0 or not (ready := pipes.select(left)):
                        raise ValueError("diff timed out")
                    for key, _ in ready:
                        chunk = key.fileobj.read(min(65536, limit + 1 - len(data)))
                        if not chunk:
                            pipes.unregister(key.fileobj)
                        elif key.fileobj is proc.stderr or len(data) + len(chunk) > limit:
                            raise ValueError("unexpected diff output")
                        else:
                            data.extend(chunk)
                status = proc.wait(timeout=max(0, end - monotonic()))
            except subprocess.TimeoutExpired as exc:
                raise ValueError("diff timed out") from exc
            finally:
                if proc.poll() is None:
                    proc.kill()
    if status != int(old != new) or bool(data) != (old != new):
        raise ValueError("unexpected diff status")
    return bytes(data)


def _restore(old, script, size):
    """Apply a forward-only script in original coordinates. Only LF ends lines."""
    budget = reader.MAX_LINES - old.count(b"\n")
    if budget < 0 or len(script) > size + MAX_OVERHEAD:
        raise ValueError("oversized RCS input")
    old.decode()
    lines = BytesIO(old).readlines()
    source = BytesIO(script)
    result = bytearray()

    def append(line):
        nonlocal budget
        if not line or (result and result[-1] != 10):
            raise ValueError("missing RCS line or terminator")
        budget -= line.endswith(b"\n")
        if budget < 0 or len(result) + len(line) > size:
            raise ValueError("oversized RCS result")
        result.extend(line)

    pos = 0
    previous = None
    while cmd := source.readline(MAX_COMMAND + 1):
        match = COMMAND.fullmatch(cmd)
        if not match:
            raise ValueError("invalid RCS command")
        op, index, count = match.groups()
        start = int(index) - (op == b"d")
        length = int(count)
        if not pos <= start <= len(lines):
            raise ValueError("invalid RCS position")
        # Adjacent changes from GNU diff form one hunk. Only a replacement
        # can begin exactly where the previous command ended.
        if previous and pos == start and (previous, op) != (b"d", b"a"):
            raise ValueError("overlapping RCS changes")
        for line in lines[pos:start]:
            append(line)
        previous = op
        pos = start
        if op == b"d":
            pos += length
            if pos > len(lines):
                raise ValueError("invalid RCS deletion")
        else:
            if length > budget + 1:
                raise ValueError("too many RCS additions")
            for _ in range(length):
                append(source.readline())
    for line in lines[pos:]:
        append(line)
    if len(result) != size:
        raise ValueError("wrong RCS result length")
    result.decode()
    return bytes(result)


def decode(wire):
    """Decode RCS and all reader replies without opening any received name."""
    if not isinstance(wire, bytes) or len(wire) > MAX_WIRE:
        raise ValueError("invalid wire size")
    meta, sep, body = wire.partition(b"\n")
    if not body.startswith(NOTE):
        return reader.decode(wire)
    if len(meta) > reader.MAX_HEADER:
        raise ValueError("oversized header")
    try:
        rows = json.loads(meta.decode())
    except RecursionError as exc:
        raise ValueError("invalid header") from exc
    if reader.header(rows) != meta + sep or len(rows) != 2:
        raise ValueError("expected canonical two-file header")
    (old_name, old_size), (new_name, new_size) = rows
    end = len(NOTE) + old_size
    if not body.startswith(b"\n", end):
        raise ValueError("missing RCS separator")
    old = body[len(NOTE):end]
    new = _restore(old, body[end+1:], new_size)
    return [(old_name, old), (new_name, new)]


def encode(files):
    """Force an RCS packet even when the previous format would be shorter."""
    if (not isinstance(files, list) or len(files) != 2
            or not all(isinstance(p, tuple) and len(p) == 2 and isinstance(p[1], bytes)
                       for p in files)):
        raise ValueError("expected two (name, bytes) pairs")
    prefix = reader.header([[name, len(data)] for name, data in files])
    (_, old), (_, new) = files
    if old.count(b"\n") + new.count(b"\n") > reader.MAX_LINES:
        raise ValueError("too many lines for RCS")
    old.decode()
    new.decode()
    wire = prefix + NOTE + old + b"\n" + _diff(old, new)
    if decode(wire) != files:
        raise ValueError("RCS round trip failed")
    return wire


def choose(files):
    """Keep the original align reply on ties and above the RCS line limit."""
    base = reader.encode(files, align=True)
    if sum(data.count(b"\n") for _, data in files) > reader.MAX_LINES:
        return base
    candidate = encode(files)
    return candidate if len(candidate) < len(base) else base
