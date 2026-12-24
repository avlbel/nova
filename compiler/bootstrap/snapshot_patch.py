"""Private snapshot facts for B4. No changes to the ordinary CLI or --guards."""

from pathlib import Path

import bind_check
import guard_patch

HERE = Path(__file__).resolve().parent


def change(source, old, new):
    if source.count(old) != 1:
        raise ValueError("review snapshot hook: " + old)
    return source.replace(old, new)


def extend(source):
    start = source.index("fn bind_names(")
    prefix, binder = source[:start], source[start:]
    binder = change(binder, "    var h: usize = 0", "    var guards = false\n    var h: usize = 0")
    binder = change(binder, "                let r = bind_guard(",
                    "                guards = true\n                let r = bind_guard(")
    end = "    return state(0, tokens.len - 1)"
    binder = change(binder, end, """    if guards {
        snapshot_types(text, &tokens, &codes, &globals, &heads, &fields,
                       &stmts, &nodes, &mut targets, &mut local)
    }
""" + end)
    return prefix + binder + (HERE / "snapshot.nova").read_text()


def program():
    return extend(guard_patch.extend(bind_check.program()))


def consumer(folder):
    file = folder / "compiler01.py"
    if file.resolve() == (HERE.parent / file.name).resolve():
        raise ValueError("private compiler required")
    before = file.read_text()
    if "self.links.shadow(term.pos)" not in before:
        raise ValueError("conditional binder required")
    old = "            t = inner(store.t)\n            snapshot = self.temp("
    new = """            fact = self.links.identifier(term.pos)
            if fact:
                t = self.links.items[fact - 1][0]
                if store.t != "Store<" + t + ">":
                    raise RuntimeError("inconsistent snapshot type")
            else:
                t = inner(store.t)
            snapshot = self.temp("""
    file.write_text(change(before, old, new))


def ordered(source):
    # Schedule has loops with identical spelling. Patch only the binder.
    original = bind_check.program()
    if not source.startswith(original):
        raise ValueError("review ordered parser")
    return program() + source[len(original):]
