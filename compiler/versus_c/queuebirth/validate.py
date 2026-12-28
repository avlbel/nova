"""Call the unchanged and candidate emitters on successful and failing inputs."""
from collections import Counter
from itertools import product
from pathlib import Path
import resource
from tempfile import TemporaryDirectory

from paired import TASKS, MODES, CCS, kernel, program, cases, expected, emit
from check import DRIVER, compile_app, test, trap
from test_queuebirth01 import SOURCE

MAX = 2**64-1


def queue(d,cc,san,mode,task,counts):
    code,layout = kernel(mode,program(mode,task))
    rows = list(cases())+[(0,MAX,0),(0,0,0)]
    rows += [(n,42,w) for n,w in product((0,8,4096),(65535,65536,65537,131072))]
    out = "".join(f'{expected("queue",*case)}\n' for case in rows)
    app = compile_app(d,code+DRIVER,cc,san)
    test(app,rows,out)
    counts["queue"] += len(rows)
    for n in (1,2**32-1,2**32):
        trap(app,(n,0,0),"23:17","zero divisor")
        trap(app,(n,MAX,0),"21:14","overflow")
        counts["order"] += 2
    for n in (0,1,2**32):
        trap(app,(n,MAX,131073),"10:16","stack capacity")
        counts["capacity"] += 1
    small = compile_app(d,code+DRIVER,cc,san,"-DNOVA_CAP=1")
    test(small,[(32,42,1)],f'{expected("queue",32,42,1)}\n')
    trap(small,(1,MAX,2),"10:16","stack capacity")
    counts["small"] += 2


def lifetime(d,cc,san,mode,counts):
    for version in ("i + 1","1"):
        source = SOURCE.replace("version = i + 1","version = "+version)
        code,info = emit(source,mode)
        layout = info["cycle"].get("compact_store",{}).get("layout")
        if mode=="regular":
            assert layout is None
        elif version=="1":
            assert layout=="Local"
        else:
            assert layout=={"local":"Local","birth":"Birth","packed":"Birth48"}[mode]
        app = compile_app(d,code+DRIVER.replace("fn_run","fn_cycle"),cc,san)
        rows = [(0,0,MAX)]
        for n in (1,2,17,4096):
            for cap in (1,2,65536,65537):
                rows.extend([(n,cap,0),(n,cap,cap-1)])
        test(app,rows,"".join(f"{n+3}\n" for n,_,_ in rows))
        counts["lifetime"] += len(rows)


def main():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    counts = Counter()
    with TemporaryDirectory() as work:
        d=Path(work)
        for cc,san,mode in product(CCS,(False,True),MODES):
            for task in TASKS:
                queue(d,cc,san,mode,task,counts)
            lifetime(d,cc,san,mode,counts)
            print(cc,"asan+ubsan" if san else "native",mode,"ok",flush=True)
    print(dict(counts))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
