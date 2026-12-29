"""Reproduce the exact binding and short-array traps without padded inputs or a timer."""
from pathlib import Path
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

from native_loop import inputs, source
from wallet_lab import CHECK_ENV, FAST, SAN

MAIN = """
static const size_t original[] = {8, 100, 11, 40};
int main(int argc, char **argv) {
    Array_0_usize data = {.len=4,.data=(size_t*)original};
    if (argc>1) {
        size_t n = argv[1][0]-'0';
        data.len=n;
        if (!n) data.data=NULL;
        fn_batch(1000, 2, &data);
        return 91;
    }
    S_Wallet before = fn_batch(1000, 2, &data);
    if (before.f_balance!=1000 || before.f_held!=60 || !before.f_ticket) return 92;
    if (data.len!=4 || data.data!=original || data.frame.stack) return 93;
    size_t fields[23];
    trial(1000,0,NULL,fields);
    if (fields[0]!=1000 || fields[11] || fields[12]) return 94;
    trial(1000,2,original,fields);
    if (fields[0]!=1000 || fields[18]!=60 || !fields[19]) return 95;
    return 0;
}
"""


def check():
    files = inputs()
    with TemporaryDirectory() as work:
        root = Path(work)
        for cc,san in (("gcc",False),("clang",False),("gcc",True)):
            histories = []
            for name in ("stock","owner"):
                code,_ = source("batch",files,0,name)
                (root/"test.c").write_text(code+MAIN)
                args=[*SAN,"-no-pie"] if san else FAST
                sp.run([cc,"-std=c11",*args,"test.c","-o","run"],cwd=root,check=True)
                if san:
                    syms=sp.check_output(["nm","-u","run"],cwd=root)
                    assert b"__asan_report_" in syms and b"__ubsan_handle_" in syms
                history=[]
                for arg in ([],["0"],["1"],["2"],["3"]):
                    p=sp.run([root/"run",*arg],cwd=root,capture_output=True,env=CHECK_ENV)
                    if arg:
                        assert p.returncode==-signal.SIGABRT and not p.stdout, p.stderr
                        assert p.stderr.endswith(b"Nova trap: index out of range\n"), p.stderr
                    else:
                        assert not p.returncode and not p.stdout and not p.stderr, (p.returncode,p.stderr)
                    history.append(p.stderr.decode().strip())
                assert history[1] == history[3] and history[2] == history[4] and history[1]!=history[2]
                histories.append(history)
            assert histories[0]==histories[1]
            print(cc, san, histories[0])


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    check()
