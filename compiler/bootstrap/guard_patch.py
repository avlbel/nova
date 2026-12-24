"""Private prototype assembly. The production binder and host remain unchanged."""

from pathlib import Path

import bind_check

HERE = Path(__file__).parent
ANCHOR = """            let s = stmts[si]
            if s.one != 0 {"""
HOOK = """            let s = stmts[si]
            if (s.kind == 3 || s.kind == 5) && has_guard(&nodes, ni, s.one) {
                let r = bind_guard(text, &tokens, &codes, &globals, &mut local, &nodes,
                                   ni, s, si, &mut targets, &mut work, space, depth)
                if r.status != 0 { return r }
                depth = r.at
                ni = s.one
                si = si + 1
                continue
            }
            if s.one != 0 {"""


def extend(source):
    if source.count(ANCHOR) != 1:
        raise ValueError("review binder hook")
    return source.replace(ANCHOR, HOOK) + (HERE / "guard_bind.nova").read_text()


def program():
    return extend(bind_check.program())


def consumer(folder):
    source = folder / "compiler01.py"
    if source.resolve() == (HERE.parent / "compiler01.py").resolve():
        raise ValueError("private compiler required")
    text = source.read_text()
    if "self.by_id = self.links.arguments" not in text:
        raise ValueError("requires table consumer")
    for old, new in (
        ('if k in self.env:\n                raise Error(term.pos, "shadowing " + k)',
         'if self.links.shadow(term.pos):\n                raise Error(term.pos, "shadowing " + k)'),
        ('            names.append(k)\n        return ok, names',
         '            self.by_id[self.links.declaration(term.pos)] = self.env[k]\n'
         '            names.append(k)\n        return ok, names'),
    ):
        if text.count(old) != 1:
            raise ValueError("review condition consumer")
        text = text.replace(old, new)
    source.write_text(text)
