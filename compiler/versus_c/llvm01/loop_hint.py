"""Isolated variants for comparing function alignment and loop metadata."""

from versus_c.llvm01 import align_hint, unroll

EXTRAS = ("entry64", "loop64", "both64")
HINT = ', !{!"llvm.loop.align", i32 64}'


class Profile(align_hint.Profile):
    MODES = (*align_hint.Profile.MODES, *EXTRAS)
    settings = {
        **align_hint.Profile.settings,
        **dict.fromkeys(EXTRAS, align_hint.Profile.settings["quad"]),
    }

    def lower(self, text, mode):
        if mode not in EXTRAS:
            return super().lower(text, mode)
        ir = super().lower(text, "quad" if mode == "loop64" else "aligned")
        self.mode = mode
        if mode == "entry64":
            return ir.replace(") align 32 {", ") align 64 {")
        token = "!{" + unroll.HINT["quad"] + "}"
        assert ir.count(token) == ir.count(", !llvm.loop !")
        return ir.replace(token, token + HINT)


class Checked(Profile, align_hint.Checked):
    pass


class Cost(Profile):
    MODES = ("llvm", "quad", "loop64")


class CostChecked(Cost, Checked):
    pass
