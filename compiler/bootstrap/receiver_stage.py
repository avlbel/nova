"""Private copy of the #385 compiler. No changes to the installation path."""
from argparse import ArgumentParser
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
SITE = """                return verdict(15, push_site - 1, 0, 0)
            }
            if decision.kind != 1 { return decision }"""
DELAYED = """                decision = verdict(15, push_site - 1, 0, 0)
            }
            if decision.kind == 15 && mode == 13 && extended && s.kind == 10 && end + 1 == s.one {
                if end - ni <= 256 && nodes[end - 1].kind != 8 {
                    decision.detail = receiver_site(text, &tokens, &nodes, &targets, &local, &heads,
                                                &types, &info, ni - 2, end, decision.at) + 1
                }
            }
            if decision.kind != 1 { return decision }"""


POSITION = "                if row.kind == 15 { row.at = nodes[row.at].at }"
ORDERED = """                if row.kind == 15 {
                    if row.detail != 0 && row.detail != row.at + 1 {
                        if !examined {
                            ordered = receiver_order(&targets)
                            examined = true
                        }
                        if ordered { row.at = row.detail - 1 }
                    }
                    row.detail = 0
                    row.at = nodes[row.at].at
                }"""


def stage(folder):
    folder.mkdir()
    target = folder / "bootstrap"
    target.mkdir()
    shutil.copyfile(HERE.parent / "runtime01.h", folder / "runtime01.h")
    for suffix in ("*.sh", "*.c", "*.h", "*.nova"):
        for path in HERE.glob(suffix):
            shutil.copyfile(path, target / path.name)
    # This file is used only with array_sources. Do not build a base profile here.
    body = target / "locals.nova"
    text = body.read_text()
    assert text.count(SITE) == 1
    anchor = "    let updates = mode >= 3"
    assert text.count(anchor) == text.count(POSITION) == 1
    text = text.replace(anchor, "    var ordered = false\n    var examined = false\n" + anchor)
    body.write_text(text.replace(SITE, DELAYED).replace(POSITION, ORDERED))
    with (target / "array_method.nova").open("a") as out:
        out.write("\n" + (HERE / "receiver_path.nova").read_text())
    return target


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("new", type=Path)
    if not __debug__:
        p.error("keep assertions")
    print(stage(p.parse_args().new))
