"""Establish that the three starting files agree with the old contract."""
from hidden import Path, build, cases, ctypes, oracle, read, tempfile

old, _ = cases()
for src in sorted(Path('base').glob('wallet.*')):
    with tempfile.TemporaryDirectory() as d:
        target = Path(d)/'before.so'
        build(src, target, old)
        lib = ctypes.CDLL(str(target))
        for k, case in enumerate(old):
            if read(lib, k, src.suffix == '.nova') != oracle(*case):
                raise ValueError((src, k, case))
        print(src, len(old))
