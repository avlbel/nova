"""Account for one assigned family. No compiler, tokenizer or judgement required."""
from common import DENIED, DONE, ROOT, TASKS, read_log
from edit import patch, phase
from prepare import response


OPS = ("card", "read", "first", "final")
BUCKETS = (*OPS, "denied")


def exchanges(task, log, count):
    """Commands and responses are separate token streams, including refusals."""
    end = 0
    for row in log:
        assert row["task"] == task and row["args"]
        assert end <= row["start_ns"] <= row["end_ns"]
        end = row["end_ns"]
        yield count(" ".join(row["args"])), count(row["text"]), end - row["start_ns"]


def preparation(task, count):
    assert task in tuple(TASKS)
    log = read_log(ROOT / "contracts" / (task + ".jsonl"))
    assert 2 <= len(log) <= 3
    for i, row in enumerate(log):
        assert row["text"] == response(task, log[:i], row["args"])
        assert (row["text"] == DONE) == (i == len(log)-1)
    sent, received, service = map(sum, zip(*exchanges(task, log, count)))
    return dict(commands=len(log), sent=sent, received=received, total=sent+received,
                service_ns=service, elapsed_ns=log[-1]["end_ns"] - log[0]["end_ns"])


def charge(setup, task, log, count):
    """Count all attempts. A repeated file name counts across snapshots too.

    Preparation is charged per assignment even if the session stopped before
    card. Empty fields denote events that never occurred. Unknown commands
    are a subset of denied commands, never charged a second time.
    """
    prep = preparation(task, count)["total"]
    out = dict(commands=len(log), sent=0, received=0, service_ns=0, elapsed_ns="",
               preparation=prep, read_commands=0, read_files=0, submissions=0,
               form_errors=0, denied=0, unknown=0, interrupted=1, resubmitted="",
               changed_patch="", first_commands="", first_charged="")
    out.update({k+"_tokens": 0 for k in BUCKETS})
    seen = set()
    started = first = None
    for i, (sent, received, ns) in enumerate(exchanges(task, log, count)):
        row = log[i]
        args, text = row["args"], row["text"]
        op = phase(log[:i], args)
        assert (op == "deny") == (text == DENIED)
        assert (op == "final") == (text == DONE)
        out["sent"] += sent
        out["received"] += received
        out["service_ns"] += ns
        if op == "deny":
            op = "denied"
            out["denied"] += 1
            out["unknown"] += int(args[0] not in OPS)
        elif op == "card":
            started = row["end_ns"]
        elif op == "read":
            out["read_commands"] += 1
            out["read_files"] += len(args)-1
            seen.update(args[1:])
        elif op == "first":
            first = args[1]
            out["submissions"] += 1
            out["first_commands"] = i+1
            out["first_charged"] = prep + out["sent"] + out["received"]
            out["form_errors"] += int(text.startswith("ошибка формы "))
        else:
            assert op == "final" and first is not None and i == len(log)-1
            out["submissions"] += 1
            out["interrupted"] = 0
            if started is not None:
                out["elapsed_ns"] = row["end_ns"] - started
            out["resubmitted"] = int(args[1] != "same")
            out["changed_patch"] = int(args[1] not in ("same", first))
            if out["resubmitted"]:
                # Final always replies DONE, even for an invalid replacement.
                try:
                    patch(task, setup["keys"][task], args[1])
                except ValueError:
                    out["form_errors"] += 1
        out[op+"_tokens"] += sent + received
    out["read_unique"] = len(seen)
    out["repeat_files"] = out["read_files"] - len(seen)
    out["total"] = out["sent"] + out["received"]
    out["charged"] = out["total"] + prep
    assert out["total"] == sum(out[k+"_tokens"] for k in BUCKETS)
    return out
