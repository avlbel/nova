"""Record immutable cards, compiler identity and distinguishing examples before enrollment."""
import argparse
import json
from pathlib import Path
from assignment import (HERE, FORMS, card, digest, schedule, versions, expression, patch,
                        role, runpacks)
from play import instruction

SEEDS = (28198, 28199)
JUDGE = runpacks.kernels.bench.judge


def frozen():
    import assignment
    return dict(
        seats=schedule(), commands={n: instruction(n) for n in schedule()},
        cards={f"{i}-{t}-{form}":digest(card(i,t,form))
               for i in range(4) for t in "ER" for form in FORMS},
        files={f:digest((HERE/f).read_text()) for f in
               ("PLAN.md","assignment.py","play.py","preflight.py")},
        kit=json.loads((runpacks.HERE/"sealed.json").read_text())["kit"],
        packets={f"{t}{i}":runpacks.digest(JUDGE.packet(t,i)[0])
                 for i in range(8) for t in "ER"},
        samples={s:[row for _,_,row in runpacks.native.inputs(s).values()] for s in SEEDS})


def probes(kit):
    assert runpacks.native.checked_kit(kit) == frozen()["kit"]
    results = {}
    for block in range(4):
        for task in "ER":
            i, old, new = role(block,task)
            a, b = versions(block, task)
            right = expression(task, i+2, new)
            alternative = next(v for v in (new[1:]+new[:1], new[2:]+new[:2]) if v != old)
            shifted = expression(task, i+2, alternative)
            cases = dict(
                target=patch(block,task,right), before=a, untouched=b,
                copied=patch(block,task,expression(task,i+2,old)),
                coefficient=patch(block,task,expression(task,i+3,new)),
                arguments=patch(block,task,shifted))
            result = {}
            for name, text in cases.items():
                answer = JUDGE.grade(kit, task, i, text)
                assert answer["status"] == ("ok" if name=="target" else "wrong"), (name,answer)
                result[name] = answer["index"]
            results[f"{block}-{task}"] = result
    return results


def serialized(data):
    return json.dumps(data, indent=2, ensure_ascii=False)+"\n"


def verify():
    data = json.loads((HERE/"locked.json").read_text())
    assert data["frozen"] == json.loads(serialized(frozen()))
    return data["probes"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--seal", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.seal and not args.kit):
        parser.error("keep assertions and use --kit for --seal")
    if args.seal:
        data = dict(frozen=frozen(), probes=probes(args.kit.resolve()))
        with (HERE/"locked.json").open("x") as out:
            out.write(serialized(data))
    expected = verify()
    if args.kit and not args.seal:
        assert probes(args.kit.resolve()) == expected
    print("verified 16 sessions, 32 cards, 2 seeds", expected if args.kit else "")
