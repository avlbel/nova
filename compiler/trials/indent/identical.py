"""Count distinct code including the final linked function bytes."""

from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import re
import tempfile
import subprocess as sp
from measure import roster
import play
import judge


def main():
    tokens = defaultdict(list)
    functions = defaultdict(list)
    for (task, sha), entries in roster().items():
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            assert not play.nova(entries[0][1], p)
            assert sha256((p / "answer.c").read_bytes()).hexdigest() == sha
            judge.build(task, p)
            code = sp.check_output(
                ["objdump", "-d", "--disassemble=fn_apply", "run"], cwd=p, text=True
            )
            data = b"".join(
                bytes.fromhex(m)
                for m in re.findall(r"^\s*[0-9a-f]+:\s+((?:[0-9a-f]{2} )+)", code, re.M)
            )
            symbols = sp.check_output(["nm", "-S", "run"], cwd=p, text=True)
            length = int(
                next(
                    s.split()[1]
                    for s in symbols.splitlines()
                    if s.endswith(" T fn_apply")
                ),
                16,
            )
            assert len(data) == length and length > 0
            for k, body in entries:
                tokens[tuple(t for t, _ in play.Parser(body).items)].append(k)
                functions[sha256(data).hexdigest()].append(k)
    print("tokens", len(tokens), list(tokens.values()))
    for sha, group in functions.items():
        print(sha, *group)


if __name__ == "__main__":
    main()
