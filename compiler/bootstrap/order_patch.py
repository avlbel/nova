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
    # Only replace the whole-module entry. Recovery after E_UNKNOWN still
    # checks a filtered set of roots through the ordinary compiler.
    driver = "        self.check_functions(self.fns)"
    for hook in (driver, "    def check_signature(self, k):", "    def complete(self, k):"):
        if text.count(hook) != 1:
            raise ValueError("changed schedule hook: " + hook)
    file.write_text(text.replace(driver, REPLAY))
