"""Instrument one isolated compiler directory. Fail on changed source anchors."""

from pathlib import Path
import shutil

HERE = Path(__file__).parent
EDITS = (
    (
        "        self.lines = []",
        """        self.links = comp.program.bindings
        self.by_id = self.links.arguments(comp.fns[k][0], self.env)
        self.lines = []""",
    ),
    (
        "        if x not in self.env:",
        """        target = self.links.identifier(p)
        if not target:""",
    ),
    ("        return self.env[x]", "        return self.by_id[target]"),
    (
        'if head.op != "id" or head.args[0] not in self.comp.fns:',
        'if head.op != "id" or not self.links.identifier(head.pos):',
    ),
    ("        name = head.args[0]", "        name = self.links.function(head.pos)"),
    (
        '                if k in self.env:\n                    raise Error(p, "shadowing " + k)',
        '                if self.links.shadow(p):\n                    raise Error(p, "shadowing " + k)',
    ),
    (
        '            elif s.op == "assign":',
        """                self.by_id[self.links.declaration(p)] = self.env[k]
            elif s.op == "assign":""",
    ),
)


def install(folder):
    file = folder / "compiler01.py"
    if file.resolve() == (HERE.parent / "compiler01.py").resolve():
        raise ValueError("need a private copy")
    text = file.read_text()
    for before, after in EDITS:
        if text.count(before) != 1:
            raise ValueError("changed binding hook: " + before)
        text = text.replace(before, after)
    shutil.copyfile(HERE / "bind_values.py", folder / "bind_values.py")
    file.write_text(text)
