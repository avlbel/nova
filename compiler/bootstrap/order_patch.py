"""Replace the whole-module visit loop in an isolated test compiler."""

from pathlib import Path

REPLAY = """        for kind, k in self.program.events:
            if kind == 1:
                if k not in self.done:
                    self.check_signature(k)
            elif kind == 2:
                if k not in self.done:
                    self.complete(k)
            elif kind == 3:
                raise Error(k, "recursive call", "E_CYCLE")
            else:
                raise ValueError("invalid visit")
        if self.done.keys() != self.fns.keys():
            raise ValueError("incomplete schedule")"""


def install(folder):
    file = folder / "compiler01.py"
    if file.resolve() == (Path(__file__).parent.parent / file.name).resolve():
        raise ValueError("need a private copy")
    text = file.read_text()
    driver = "        for k in self.fns:\n            self.visit(k, [])"
    if text.count(driver) != 1 or text.count("self.visit(") != 2:
        raise ValueError("changed visit hook")
    start = text.index("    def visit(self, k, path):")
    sig = text.index("        p, params, ret, body = self.fns[k]", start)
    end = text.index("        # Visit actual calls only.", sig)
    build = text.index("        f = self.checked_function(k, params, ret, body)", end)
    text = (
        # Keep the original DFS entry for partial01.recover. Its roots are
        # filtered after E_UNKNOWN and the whole-program prefix may be truncated.
        text[:sig]
        + "        body = self.fns[k][3]\n        self.check_signature(k)\n\n"
        + text[end:build]
        + "        self.complete(k)\n\n"
        + "    def check_signature(self, k):\n"
        + text[sig:end]
        + "    def complete(self, k):\n        _, params, ret, body = self.fns[k]\n"
        + text[build:]
    )
    file.write_text(text.replace(driver, REPLAY))
