import ctypes, tempfile
from pathlib import Path
from build import build, read
src=next(Path('.').glob('wallet.*'))
with tempfile.TemporaryDirectory() as d:
    p=Path(d)/'public.so'
    build(src,p,[(100,[(8,70),(1,40)]),(100,[(8,70),(9,1)])])
    lib=ctypes.CDLL(str(p))
    for k, expected in enumerate([(100,5,30,70,1),(30,0,30,0,0)]):
        row=read(lib,k,src.suffix=='.nova')
        assert tuple(row[i] for i in (0,15,18,22,23))==expected,row
print('PASS')
