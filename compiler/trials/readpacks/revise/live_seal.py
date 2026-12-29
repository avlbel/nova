"""Verify the frozen tasks, common guide, packet reconstruction and write barriers."""
from hashlib import sha256
import sys

from live import DENIED, DONE, FULL, HERE, SEED, TASK, Session, foreign, instruction, schedule, versions
from seal import serialize, text_id, verify
from snapshot_client import rcs


def frozen():
    verify()
    cards, prompts = {}, {}
    for seat, (group, order, form) in schedule().items():
        prompts[seat] = instruction(seat)
        for control in ("lost", "changed", "normal"):
            session = Session(seat)
            for task in order:
                a, b, c = (s.encode() for s in versions(group, task))
                key = seat, task
                assert session.send(["new"], None) == DENIED
                old = session.send(["card"], None)
                assert old.endswith(a.decode()) and session.doc.read().data == b
                assert session.send(["update", "extra"], None) == DENIED
                update = session.send(["update"], None)
                body = update.removeprefix(TASK + "\n\n").encode()
                if form == "full":
                    assert body == FULL + c
                else:
                    assert body.startswith(rcs.NOTE)
                    assert rcs._restore(a, body[len(rcs.NOTE):], len(c)) == c
                cards[seat + "-" + task] = [text_id(old), text_id(update)]
                assert session.send(["first", "bad"], None) == DENIED
                assert session.send(["first", "(u+v)%m"], lambda _: "0") == "0"
                if control == "normal":
                    assert session.send(["old"], None) == a.decode()
                    assert session.send(["new"], None) == c.decode()
                    assert session.send(["final", "same"], None) == DONE
                else:
                    after = foreign(c) if control == "changed" else c
                    if control == "changed":
                        session.doc.publish(after)
                    else:
                        session.client.evict()
                    assert not session.client.commit(key, session.doc)
                    assert session.doc.read().data == after
                    # This trial ends on conflict. Replay the prefix before testing
                    # the second task, so the two controls never share a failure.
                    if task == order[0]:
                        session = Session(seat)
                        for args in (["card"], ["update"], ["first", "u%m"], ["final", "v%m"]):
                            assert session.send(args, lambda _: "0") != DENIED
            assert session.send(["card"], None) == DENIED
    files = ("LIVE_PLAN.md", "live.py", "live_seal.py", "snapshot_cost.py",
             "../snapshot_client.py", "locked.json", "programs.json", "measure.py", "pricing.py")
    hashes = {f: sha256((HERE / f).read_bytes()).hexdigest() for f in files}
    return serialize(dict(seed=SEED, seats=schedule(), prompts=prompts, cards=cards, files=hashes))


def verify_live():
    assert (HERE / "live_locked.json").read_text() == frozen()


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] not in ([], ["--new"]):
        raise SystemExit("keep assertions, use --new only before enrollment")
    if len(sys.argv) > 1:
        data = frozen()
        with (HERE / "live_locked.json").open("x") as out:
            out.write(data)
    verify_live()
    print("verified", len(schedule()), "sessions")
