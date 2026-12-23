"""C11 must stay valid under -Werror even if Nova traps on a literal divisor."""

from pathlib import Path
import os
import signal
import subprocess as sp
import tempfile
import unittest

from compiler01 import Compiler, Error
from ir01 import optimize

SOURCE = """fn div(a:i32)->i32{return a / 0}
fn rem(a:usize)->usize{return a % 00}
fn both(a:i32,b:i32)->i32{return (a+b) % 0}
fn lazy(a:usize,skip:bool)->bool{return skip || a / 0 == 1}
fn live(a:i32,b:i32)->i32{return a / b}
fn branch(a:i32,b:bool)->i32{
    if b {return a}
    return a%0
}
fn unsigned(a:usize)->usize{return (a-1)/0}
fn inner(a:i32,b:i32)->i32{return (a/b) / 0}
"""
MAIN = """
int main(int argc,char **argv){
    if(argc != 2)return 2;
    switch(argv[1][0]){
        case 'd':return fn_div(9);
        case 'r':return (int)fn_rem(7);
        case 'o':return fn_both(INT32_MAX,1);
        case 't':return fn_both(8,1);
        case 'l':return fn_lazy(0,false);
        case 'v':return fn_live(7,0);
        case 'b':return fn_branch(2,false);
        case 'u':return (int)fn_unsigned(0);
        case 'i':return fn_inner(1,0);
        case 's':return !(fn_branch(7,true)==7 && fn_lazy(0,true) && fn_live(-7,2)==-3);
    }
    return 3;
}
"""


class LiteralZero(unittest.TestCase):
    def test_literal_zero(self):
        for mode in ("plain", "ranges", "ir"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as work:
                compiler = (
                    optimize(SOURCE)[0]
                    if mode == "ir"
                    else Compiler(SOURCE, opt_ranges=mode == "ranges")
                )
                code = compiler.build(library=True)
                for name in compiler.done:
                    self.assertTrue(compiler.info[name]["may_trap"])
                app = Path(work) / "app"
                flags = ["-std=c11", "-O2", "-Werror"]
                if os.getenv("LANE_SANITIZE"):
                    flags.extend(
                        [
                            "-fsanitize=address,undefined",
                            "-fno-sanitize-recover=all",
                            "-no-pie",
                        ]
                    )
                sp.run(
                    ["cc", *flags, "-x", "c", "-", "-o", app],
                    text=True,
                    input=code + MAIN,
                    check=True,
                )
                for cmd, site in [
                    ("d", "1:27"),
                    ("r", "2:31"),
                    ("o", "3:35"),
                    ("t", "3:34"),
                    ("l", "4:49"),
                    ("v", "5:34"),
                    ("b", "8:12"),
                    ("u", "10:37"),
                    ("i", "11:36"),
                    ("s", None),
                ]:
                    result = sp.run(
                        [app, cmd], cwd=work, capture_output=True, timeout=10
                    )
                    why = "overflow" if cmd in ("o", "u") else "zero divisor"
                    expected = f"{site}: Nova trap: {why}\n".encode() if site else b""
                    self.assertEqual(
                        (result.returncode, result.stdout, result.stderr),
                        (-signal.SIGABRT if site else 0, b"", expected),
                        cmd,
                    )

    def test_type_check_before_generation(self):
        for s in (
            "fn bad(a:i32)->i32{return a/false}",
            "fn bad(a:usize)->usize{return missing%0}",
            "fn bad(a:usize)->usize{return 1+true/0}",
        ):
            with self.assertRaises(Error):
                Compiler(s).build(library=True)
