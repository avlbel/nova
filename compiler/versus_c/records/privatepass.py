"""Outline a checked, total producer with two independent field projections."""

from nova01 import ctype, deref, inner, unique
from versus_c.pipeline.entry import annotate, ATTRIBUTES
from versus_c.pipeline.partition import SplitCompiler
from versus_c.records.fieldpass import Carry


class Private(Carry):
    isolate = True
    exclusive = True

    def __init__(self, text):
        self.helpers = {}
        super().__init__(text)

    def fast_path(self, key, params, count, views, lines):
        if views[0].field == views[1].field:
            return lines
        args = ["size_t n"]
        call = [f"v_{count}->len"]
        scope = []
        for name, typ in params.items():
            # Only the three writes require exclusivity. Read-only inputs
            # can be identical. No array method or borrow can escape here.
            box = ctype(deref(typ))
            word = ctype(inner(deref(typ)))
            qual = "restrict " if unique(typ) and self.exclusive else ""
            args.append(f"{word} *{qual}data_{name}")
            call.append(f"v_{name}->data")
            scope += [
                f"{box} box_{name} = {{.data=data_{name},.len=n}};",
                f"{box} *v_{name} = &box_{name};",
            ]
        style = (
            "__attribute__((noinline))"
            if self.isolate
            else "inline __attribute__((always_inline))"
        )
        header = f"static {style} size_t internal_{key}({', '.join(args)}) {{"
        self.helpers[key] = "\n".join([header, *scope, *lines, "}", ""])
        return [
            f"if (!v_{count}->len) return 0;",
            f"return internal_{key}({', '.join(call)});",
        ]

    def build(self, library=False):
        # Apply the existing entry policy to plan owners, including renamed
        # library functions. Insert each helper after the type definitions.
        code = SplitCompiler.build(self, library)
        for key in self.plans:
            code = annotate(code, self.done[key], self.policy)
            if key in self.helpers:
                target = ATTRIBUTES[self.policy] + self.done[key]
                assert code.count(target) == 1
                code = code.replace(target, self.helpers[key] + target)
        return code


class Shared(Private):
    exclusive = False


class Inline(Private):
    isolate = False
