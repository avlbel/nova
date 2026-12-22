"""Isolated LLVM probe. Only consume IR from the quad experiment."""

from versus_c.llvm01 import unroll


class Profile(unroll.Profile):
    MODES = ("llvm", "quad", "aligned")
    settings = {**unroll.Profile.settings, "aligned": unroll.Profile.settings["quad"]}

    def lower(self, text, mode):
        if mode != "aligned":
            return super().lower(text, mode)
        ir = super().lower(text, "quad")
        self.mode = mode
        if ", !llvm.loop !" not in ir:
            return ir
        # quad emits this metadata exclusively on a proven neighbor latch.
        lines = ir.splitlines(keepends=True)
        header = None
        for i, line in enumerate(lines):
            if line.startswith("define "):
                header = i
            elif line.startswith("}"):
                header = None
            elif ", !llvm.loop !" in line:
                assert header is not None
                if lines[header].endswith(") {\n"):
                    lines[header] = lines[header][:-3] + " align 32 {\n"
                assert lines[header].endswith(") align 32 {\n")
        return "".join(lines)


class Checked(Profile, unroll.Checked):
    pass
