"""Additional checks of selected nested values, references and first stops."""
from pathlib import Path
import signal
import sys
from tempfile import TemporaryDirectory

from audit import checked, expanded
from exercise import build, result, run

BODIES = {
    "empty-copy": "(void)fn_get(fn_mark()); return 0;",
    "nominal-siblings": """
        S_Both v = fn_join((S_Leaf){7}, (S_Twin){-9});
        return v.f_x.f_x != 7 || v.f_y.f_x != -9;
    """,
    "interleaved-headers": """
        S_Pair v = fn_p(-100);
        return v.f_a.f_x != -99 || v.f_b.f_x != -100;
    """,
    "mixed-fields": """
        S_Entry a = fn_build((S_Value){-17, true, SIZE_MAX}, (S_Flag){false});
        S_Entry b = fn_build((S_Value){42, true, 12}, (S_Flag){true});
        return a.f_live || !b.f_live || a.f_n != SIZE_MAX || fn_read(a) != -17 ||
               a.f_k != -17 || fn_read(b) != 42 || b.f_n != 12 || !b.f_f.f_ready;
    """,
    "swap-values": """
        S_Pair p = {{-3},{4}}, v = fn_swap(p);
        return v.f_a.f_x != 4 || v.f_b.f_x != -3 || p.f_a.f_x != -3;
    """,
    "copy-edit-store": """
        S_Pair p = {{99},{-22}};
        if (argc > 1) p.f_a.f_x = INT32_MAX;
        S_Pair v = fn_edit(p);
        return v.f_a.f_x != 100 || v.f_b.f_x != -22 || p.f_a.f_x != 99;
    """,
    "replace-literal": """
        S_Box v = fn_f((S_Box){{2}});
        return v.f_a.f_x != 7;
    """,
    "copy-into-call": "return fn_read((S_Box){{-13}}) != -13;",
    "indexed-read": "return fn_take(&input, 1).f_x != -2;",
    "indexed-write": """
        fn_put(&input, 1, (S_Leaf){9});
        return buf[0].f_a.f_x != 1 || buf[1].f_a.f_x != 9 || input.len != 2;
    """,
    "indexed-copy": """
        fn_copy(&input, argc > 1 ? 2 : 1, argc > 2 ? 3 : 0);
        return buf[0].f_a.f_x != 1 || buf[0].f_b.f_x != 7 ||
               buf[1].f_a.f_x != -2 || buf[1].f_b.f_x != 1;
    """,
    "array-push": """
        fn_put(&input, (S_Box){{66}});
        if (argc > 1) fn_put(&input, (S_Box){{67}});
        return buf[0].f_a.f_x != 1 || buf[1].f_a.f_x != -2 || buf[2].f_a.f_x != 66 ||
               input.len != 3 || stack.top != 3;
    """,
}
TRAPS = {
    "copy-edit-store": [("6:7", "overflow")],
    "indexed-copy": [("4:53", "index out of range"), ("4:63", "index out of range")],
    "array-push": [("3:39", "stack capacity")],
}


def main(name):
    prefix = ""
    if name.startswith("indexed-") or name == "array-push":
        kind = "Pair" if name == "indexed-copy" else "Box"
        prefix = f"""
        S_{kind} buf[3] = {{0}};
        buf[0].f_a.f_x = 1;
        buf[1].f_a.f_x = -2;
        NStack stack = {{.data=buf, .capacity=3}};
        Array_0_{kind} input = {{enter_frame(&stack), 2, buf}};
        resize_frame(input.frame, 2, "input");
        """
        if kind == "Pair":
            prefix += "buf[0].f_b.f_x = 7;"
    return ("\nint main(int argc, char **argv) {\n"
            "    if (argc > 1 && argv[1][0] != 'e') return 2;\n"
            + prefix + BODIES[name] + "\n}\n").encode()


def exercise(cli, kit, root):
    files = {k: v for k, v, target in expanded() if target == "allow"}
    path = root / "probe.nova"
    exe = root / "test"
    for name in BODIES:
        path.write_bytes(files[name])
        plain = run([cli, "--library", "--emit-c", path])
        error, emitted = checked(kit, files[name])
        assert not error
        for tag, code in (("A3", plain), ("candidate", emitted)):
            for cc in ("gcc", "clang"):
                for san in (False, True):
                    build(exe, code+main(name), cc, san)
                    result(exe, [])
                    for i, (pos, message) in enumerate(TRAPS.get(name, []), 1):
                        result(exe, ["error"]*i, -signal.SIGABRT,
                               stderr=f"{pos}: Nova trap: {message}\n".encode())
                    print(name, tag, cc, int(san), 1+len(TRAPS.get(name, [])), flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("python3 -BS values.py NOVA A15")
    with TemporaryDirectory() as work:
        exercise(Path(sys.argv[1]).absolute(), Path(sys.argv[2]).absolute(), Path(work))
