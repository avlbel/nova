"""Public declarations and x86-64 named relocations in the caller, outside the series."""
import re
from tempfile import TemporaryDirectory
from pathlib import Path

from study import ARMS, CC, build, command, digest, inputs, source

if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    files = inputs()
    old = None
    with TemporaryDirectory() as work:
        root = Path(work)
        for block in range(6):
            for name in ARMS[2:]:
                code, audit = source(files, block, name)
                declarations = sorted(re.findall(r"^\w+ fn_\w+\(.*\) \{", code, re.M))
                if old is None:
                    old = declarations
                assert len(declarations)==24 and declarations==old
                print(block, name, len(code.encode()), digest("\n".join(declarations).encode()), audit)
                if block:
                    continue
                for cc in CC:
                    build(root, cc, name, code)
                    for fn in ("trial","fn_simulate"):
                        raw = command(root,"objdump","-dr","--disassemble="+fn,"solution.o")
                        assert "<"+fn+">:" in raw
                        refs = sorted(set(re.findall(r"R_X86_64_\w+\s+(fn_\w+)",raw)))
                        print(cc,fn,refs)
