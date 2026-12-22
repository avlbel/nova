"""Request a different unroll factor only on proven neighbor loops."""

from versus_c.llvm01 import cursor, neighbor, short_passes

HINT = {
    "single": '!"llvm.loop.unroll.disable"',
    "quad": '!"llvm.loop.unroll.count", i32 4',
}
CANDIDATES = tuple(HINT)


class Profile(neighbor.Current):
    MODES = ("llvm", "current", *CANDIDATES)
    settings = {
        **neighbor.Current.settings,
        **dict.fromkeys(CANDIDATES, neighbor.Current.settings["current"]),
    }

    def lower(self, text, mode):
        if mode not in CANDIDATES:
            return super().lower(text, mode)
        self.mode = mode
        metadata = []

        class Rows(neighbor.CurrentRows):
            def jump(self, label):
                # The cursor proof excludes calls, other loops, break and
                # continue. Only the latch jumps to an already emitted label.
                if (
                    self.bound
                    and self.current is not None
                    and label + ":" in self.lines
                ):
                    number = len(metadata)
                    metadata.append(
                        f"!{number} = distinct !{{!{number}, !{{{HINT[mode]}}}}}\n"
                    )
                    self.end(f"br label %{label}, !llvm.loop !{number}")
                else:
                    super().jump(label)

        return cursor.lower(text, "both", rows=Rows) + "".join(metadata)


class Checked(Profile, short_passes.Checked):
    pass
