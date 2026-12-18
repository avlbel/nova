"""Separate confirmation on existing programs, with the original comparison rules."""
import argparse
import json
import os
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from impact.compare import compare, snapshot
from impact.study import cli
from nova01 import Compiler

COMPACT = """
int main(void) {
    Array_0_Item a=open_Array_0_Item(NULL,"driver");
    resize_frame(a.frame,3,"driver");
    a.len=3;
    a.data[0]=(S_Item){.f_id=7,.f_stock=3};
    a.data[1]=(S_Item){.f_id=8,.f_stock=0};
    a.data[2]=(S_Item){.f_id=9,.f_stock=2};
    size_t n=fn_compact(&a);
    if(n!=a.len || n<2 || n>3) abort();
    printf("%zu",n);
    for(size_t i=0;i<n;i++) printf(" %d", a.data[i].f_id);
    leave_frame(&a.frame);
    printf(" %d\\n", fn_main());
    return 0;
}
"""
WALLET = """
int main(void) {
    S_Wallet s=fn_deposit(fn_start(100),50);
    printf("%zu %zu %zu %zu %zu %zu %zu %zu\\n",
           fn_available(s), fn_purchase(s,120).f_last, fn_charge(s,120).f_last,
           fn_apply_event(s,1,120).f_last, fn_can_buy(s), fn_report(s,18),
           fn_simulate(1,1,18), fn_allowance(s));
    return 0;
}
"""


def run(text, driver):
    code = Compiler(text).build(True)
    flags = []
    if os.getenv("LANE_SANITIZE"):
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / "probe"
        sp.run(["cc", "-std=c11", "-O2", *flags, "-x", "c", "-", "-o", exe],
               input=code+driver, text=True, check=True)
        result = sp.run([exe], capture_output=True, text=True, check=True, timeout=5, cwd=d)
        assert not result.stderr
        return [int(x) for x in result.stdout.split()]


def check():
    controls = [
        ("examples/v01/compact.nova", "item.stock > 0", "item.stock >= 0", COMPACT,
         [[2, 7, 9, 0], [3, 7, 8, 9, 1]]),
        ("edit/base/wallet.nova", "fn available(s: Wallet) -> usize {\n    return s.balance",
         "fn available(s: Wallet) -> usize {\n    return s.low", WALLET,
         [[150, 0, 0, 0, 150, 150, 23, 500], [100, 5, 5, 5, 100, 100, 1, 500]]),
    ]
    data = {}
    for path, old, new, driver, expected in controls:
        src = (HERE.parent / path).read_text()
        assert src.count(old) == 1
        texts = (src, src.replace(old, new))
        snaps = [snapshot(text) for text in texts]
        for text, snap in zip(texts, snaps):
            assert cli(text, snap)["exit"] == 0
        actual = [run(text, driver) for text in texts]
        assert actual == expected, (path, actual)
        data[path] = {"observed": actual, "diff": compare(*snaps)}
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    evidence = check()
    if args.save:
        with args.save.open("x") as f:
            json.dump(evidence, f, indent=2)
            f.write("\n")
    else:
        assert evidence == json.loads((HERE / "existing.json").read_text())
    for name, item in evidence.items():
        print(name, item["observed"], list(item["diff"]["facts"]), list(item["diff"]["review"]))
