"""Install the direct field consumer only in a private --snapshots derivative."""

from pathlib import Path
import shutil

import bind_check
import snapshot_fields
from snapshot_patch import change

HERE = Path(__file__).resolve().parent


def ordered(source):
    base = bind_check.program()
    if not source.startswith(base):
        raise ValueError("review ordered parser")
    return snapshot_fields.program() + source[len(base):]


def consumer(folder):
    edits = {
        "materialize.py": [
            ("        stack.append((label, Node(pos, op, tuple(args))))",
             """        node = Node(pos, op, tuple(args))
        if op == "field":
            node.member_token = data
        stack.append((label, node))"""),
        ],
        "tree_adapter.py": [
            ("from bind_values import Targets", "from member_values import Members as Targets"),
            ("                    self.entities.add(key)",
             """                    self.entities.add(key)
                    self.bindings.register(key, table, fields, lo, hi)"""),
        ],
        "compiler01.py": [
            ("return self.comp.records.get(u, {}).get(a[1])",
             "return self.links.member(x, u, self.comp.records)"),
            ("t = self.comp.records.get(v.t, {}).get(a[1])",
             "t = self.links.member(x, v.t, self.comp.records)"),
        ],
    }
    sources = {}
    for name, changes in edits.items():
        path = folder / name
        if path.resolve().parent != folder.resolve() or folder.resolve() in (HERE, HERE.parent):
            raise ValueError("private compiler required")
        text = path.read_text()
        if name == "compiler01.py" and "inconsistent snapshot type" not in text:
            raise ValueError("snapshot types required")
        for old, new in changes:
            text = change(text, old, new)
        sources[path] = text
    shutil.copyfile(HERE / "member_values.py", folder / "member_values.py")
    for path, text in sources.items():
        path.write_text(text)
