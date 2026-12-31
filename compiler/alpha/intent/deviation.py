"""One self-reported file read outside the editor. Do not lose or replace a seat."""
import json
import sys
from evaluate import ARMS, ROOT, joined, load, price, seats


def extra(recount=False):
    note = json.loads((ROOT / "deviation.json").read_text())
    assert note["reported_by_participant"] and note["full"] and note["before"] == "start"
    assert note["tool"] == "order.py" and note["command"] == "cat work/alpha35/order.py"
    incoming = next(r["tokens"] for r in load("observed.jsonl") if r.get("tool") == note["tool"])
    outgoing = 7
    if recount:
        import tiktoken
        codec = tiktoken.get_encoding("o200k_base")
        assert len(codec.encode((ROOT / note["tool"]).read_text())) == incoming
        assert len(codec.encode(note["command"])) == outgoing
    return note["seat"], incoming, outgoing


def sensitivity(recount=False):
    data = list(joined())
    seat, a, b = extra(recount)
    block = seats()[seat][:2]
    print("extra", seat, *seats()[seat], "input", a, "output", b)
    print("population task n_body n_hint total_body total_hint per_body per_hint hint_saving_pct")
    for kind in ("editor", "including_read", "without_seat", "without_block"):
        rows = data
        if kind == "including_read":
            rows = [dict(x, incoming=x["incoming"]+a, outgoing=x["outgoing"]+b)
                    if x["seat"] == seat else x for x in data]
        if kind == "without_seat":
            rows = [x for x in data if x["seat"] != seat]
        if kind == "without_block":
            rows = [x for x in data if seats()[x["seat"]][:2] != block]
        for task in ("D", "T", "all"):
            v, w = [price([x for x in rows if x["mode"] == mode and task in ("all", x["task"])])
                    for mode in ARMS]
            assert v[1] and w[1]
            print(kind, task, v[1], w[1], v[0], w[0], f"{v[2]:.2f}", f"{w[2]:.2f}",
                  f"{100 * (1 - w[2]/v[2]):.2f}")


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] not in ([], ["--recount"]):
        raise SystemExit("python3 -B deviation.py [--recount]")
    sensitivity(len(sys.argv) > 1)
