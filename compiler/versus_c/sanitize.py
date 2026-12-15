"""Audit the same kernels separately from timing."""
from compare import CC, ENTITIES, MODES, Path, source, sp, tempfile


def run(d):
    flags = ["-O1", "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    for kind in ENTITIES:
        hashes = set()
        for mode in MODES:
            exe = d / f"{kind}-{mode}"
            program = source(kind, mode) + """
int main(void) {
    printf("%zu\\n", fn_run(5000000, 1741, 7));
    printf("%zu\\n", fn_run(10000, 0, 1));
    printf("%zu\\n", fn_run(500000, 99, 16384));
    return 0;
}
"""
            sp.run(CC + flags + ["-x", "c", "-", "-o", exe],
                   input=program, text=True, check=True)
            hashes.add(sp.check_output([exe]))
        if len(hashes) != 1:
            raise ValueError(kind)
        print(kind, "OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
