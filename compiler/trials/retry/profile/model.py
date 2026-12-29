"""Independent byte model. No Nova parser and no incremental state transitions."""
from array import array
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import re
from struct import Struct
import sys

HERE = Path(__file__).resolve().parent
FILES = ("fields", "first_forward", "loan", "origin", "precedence")
PARTS = "source", "shuffle"
N = 524288
LANES = 4
FIELDS = ("bytes", "lines", "line_len", "max_line", "last_line", "empty_lines", "words",
          "word_len", "max_word", "last_word", "digits", "upper", "lower", "underscores",
          "blanks", "high")
FRAME = Struct("<16Q")


def digest(raw):
    return sha256(raw).hexdigest()


def truth(text):
    lines = text.split(b"\n")
    lengths = [m.end()-m.start() for m in re.finditer(rb"[A-Za-z0-9_]+", text)]
    current = 0
    if text and re.match(rb"[A-Za-z0-9_]", text[-1:]):
        current = lengths[-1]
    finished = lengths[:-1] if current else lengths
    return (len(text), len(lines)-1, len(lines[-1]), max(map(len,lines)),
            len(lines[-2]) if len(lines)>1 else 0, lines[:-1].count(b""), len(lengths), current,
            max(lengths, default=0), finished[-1] if finished else 0,
            len(re.findall(b"[0-9]",text)), len(re.findall(b"[A-Z]",text)),
            len(re.findall(b"[a-z]",text)), text.count(b"_"), text.count(b" ")+text.count(b"\t"),
            len(re.findall(b"[\x80-\xff]",text)))


@lru_cache(maxsize=1)
def inputs():
    data = b"".join((HERE.parents[2]/"bootstrap"/(f+".nova")).read_bytes() for f in FILES)
    source = (data*((N+len(data)-1)//len(data)))[:N]
    mixed = bytearray(source)
    Random(29190).shuffle(mixed)
    return dict(zip(PARTS,(source,bytes(mixed))))


def probes():
    for text in (b"AbC_9!!x\t_y\n012\n\n hi__X\r\n", b"\xff\n\n..ALPHA_4\x00Z\x80 ",
                 b"$/09:@AZ[\\^_\x60az{\x7f\x80\xff"):
        for i in range(len(text)+1):
            yield text[:i]
    yield bytes(range(256))
    yield bytes(reversed(range(256)))
    yield b"_"*65537
    yield b"\n"*65537
    yield b"ABCD"*16384 + b"\n\n" + b"x"*256


def frame(raw):
    assert sys.byteorder == "little" and array("Q").itemsize == 8
    return len(raw).to_bytes(8,"little")+array("Q", iter(raw)).tobytes(), FRAME.pack(*truth(raw))*LANES


def fingerprints():
    data = {}
    for part, raw in inputs().items():
        feed, reply = frame(raw)
        data[part] = dict(raw=digest(raw), input=digest(feed), reply=digest(reply), fields=truth(raw))
    raw = list(probes())
    data["checks"] = dict(cases=len(raw), hashes=[(digest(t),digest(frame(t)[1])) for t in raw])
    return json.dumps(data, sort_keys=True, indent=1)+"\n"


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    print(fingerprints(), end="")
