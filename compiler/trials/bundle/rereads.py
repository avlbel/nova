"""Post hoc decomposition of these complete first-try successes. Run in bundle/."""
import csv
import json
from pathlib import Path


def split(row, log):
    r = {k: int(v) for k, v in row.items() if v.isdecimal()}
    assert r["first"] == r["final"] == 1 and r["program"] == r["denied"] == 0
    args = [e["args"] for e in log]
    assert args[:2] == [["card"], ["read", *"abcdefgh"]] and args[-1] == ["final", "same"]
    i = r["repair_commands"] - 1
    assert args[i][0] == "first" and log[i]["text"] == "отказов B4 0"
    pre, post = args[2:i], args[i+1:-1]
    check = [["check", "all"]]
    assert pre in ([], check) and len(post) <= 1
    repeat = bool(post and post[0][0] == "read")
    assert repeat or post in ([], check)
    assert r["check_all"] == len(pre) + (post == check) <= 2 * r["series"]
    assert r["read_commands"] == 1 + repeat
    files = r["read_files"] - r["read_unique"]
    assert files == (len(post[0]) - 1 if repeat else 0)
    # The only optional action after the first successful patch is read OR check all.
    tail = r["charged"] - r["repair_charged"] - r["final_tokens"]
    assert tail >= 0 and bool(tail) == bool(post)
    reread = tail if repeat else 0
    return dict(patch=args[i], before=len(pre), after=int(post == check), files=files,
                repair=r["repair_charged"], full=r["charged"], reread=reread,
                fixed=r["charged"]-reread, card=r["series_card_extra"], checks=r["check_all_tokens"])


def main():
    if not __debug__:
        raise SystemExit("keep assertions enabled")
    seats = json.loads(Path("sealed.json").read_text())["seats"]
    logs = {s: [json.loads(x) for x in Path("sessions", s+".jsonl").read_text().splitlines()]
            for s in seats}
    data = {}
    with open("scores.csv", newline="") as src:
        for row in csv.DictReader(src):
            seat, task = row["seat"], row["task"]
            p, arm = int(row["pair"]), int(row["series"])
            assert (p, arm) == (seats[seat]["pair"], seats[seat]["series"])
            key = p, arm, task
            assert key not in data
            data[key] = split(row, [e for e in logs[seat] if e["task"] == task])
    pairs = range(6)
    assert len(data) == 24
    for p in pairs:
        for t in "ER":
            a, b = [data[p, s, t] for s in (0, 1)]
            assert a["patch"] == b["patch"]
            assert b["fixed"] - a["fixed"] == b["card"] + b["checks"]
    fields = "repair full reread files fixed".split()
    print("pair", *(f+s for f in fields for s in "01"), "before1 after1 card1 checks1")
    for p in [*pairs, "all"]:
        def total(field, arm):
            return sum(r[field] for (q, side, _), r in data.items() if side == arm and p in (q, "all"))
        print(p, *(total(f, s) for f in fields for s in (0, 1)),
              *(total(f, 1) for f in ("before", "after", "card", "checks")))


if __name__ == "__main__":
    main()
