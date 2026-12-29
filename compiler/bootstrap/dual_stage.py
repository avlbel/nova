"""Stage the private assignment diagnostic in a separate directory. Keep source files intact."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
SITE = "                if lhs.kind != 1 { return lhs }"
CANDIDATE = """                if lhs.kind == 15 && mode == 13 && extended {
                    if s.one < ni + 3 || s.one - ni > 256 { return lhs }
                    if info[s.one - 1].start != ni || info[s.one - 2].start != ni + 1 { return lhs }
                    var rejected = lhs
                    rejected.detail = dual_site(text, &tokens, &nodes, &targets, &local, &heads,
                                                &fields, &types, h, ni, s.one, s.two)
                    return rejected
                }
""" + SITE
POSITION = "                if row.kind == 15 { row.at = nodes[row.at].at }"
FINAL = """                if row.kind == 15 {
                    if row.detail != 0 {
                        if !examined {
                            ordered = receiver_order(&targets)
                            examined = true
                        }
                        if ordered { row.at = row.detail - 1 }
                    }
                    row.detail = 0
                    row.at = nodes[row.at].at
                }"""


def baseline(folder):
    folder.mkdir()
    target = folder / "bootstrap"
    target.mkdir()
    shutil.copyfile(HERE.parent/"runtime01.h", folder/"runtime01.h")
    for suffix in ("*.sh","*.c","*.h","*.nova"):
        for path in HERE.glob(suffix):
            shutil.copyfile(path,target/path.name)
    # Preserve the input of the two historical transforms after installation.
    before = (HERE / "dual-shell/before.sh").read_bytes()
    assert sha256(before).hexdigest() == "48a7a3a7311a6e8b858b605082884af9e5676c8f930e6489d7c0e1d64e6a6bf7"
    (target/"owner_sources.sh").write_bytes(before)
    # This historical collector expects the single-owner emitter interface.
    emitter = (HERE / "pair-stage/before.txt").read_bytes()
    assert sha256(emitter).hexdigest()=="f4d0d281be47551d22ec0214efcbb2b2eb7ab1a81c22f1c50a6fa762699e2b48"
    (target/"owner_emit.nova").write_bytes(emitter)
    return target


def stage(folder):
    target = baseline(folder)
    body = target/"locals.nova"
    text = body.read_text()
    anchor = "    let updates = mode >= 3"
    assert text.count(anchor)==text.count(SITE)==text.count(POSITION)==1
    text = text.replace(anchor,"    var ordered = false\n    var examined = false\n"+anchor)
    # Base and discard collect locals.nova directly and have no owner helpers.
    # Only the owner transform (also used by counter) reads the private input.
    (target/"owner-locals.input").write_text(text.replace(SITE,CANDIDATE).replace(POSITION,FINAL))
    collector = target/"owner_sources.sh"
    script = collector.read_text()
    source = ' locals.nova > "$work/locals.nova"'
    assert script.count(source) == 1
    collector.write_text(script.replace(source, ' owner-locals.input > "$work/locals.nova"'))
    # Only the dependency-order guard is shared with the separate receiver study.
    prior = (HERE / "receiver_path.nova").read_text().split("// The prefix consists")[0]
    assert prior.count("fn ")==1 and "fn receiver_order(" in prior
    with (target/"owner.nova").open("a") as out:
        out.write("\n"+prior+(HERE/"dual_site.nova").read_text())
    return target


if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("folder",type=Path)
    if not __debug__:
        p.error("keep assertions")
    print(stage(p.parse_args().folder))
