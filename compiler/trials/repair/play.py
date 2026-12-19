"""Run one anonymous participant's restricted terminal. No grading code needed."""
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import time_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.repair.case import (ARM, CLIENTS, LAUNCH, LIMIT, OLD, SPEC, convert, digest,
                                intro, module, prices)
from trials.repair.native import build, invoke
from impact.batch.review import brief, inspect


def token_counter():
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    return lambda text: len(enc.encode(text, disallowed_special=()))


def feedback(lang, code, show):
    try:
        nova = convert(code, lang)
    except ValueError as exc:
        return "format", str(exc)
    with tempfile.TemporaryDirectory() as tmp:
        try:
            exe, _ = build(Path(tmp), lang, code)
        except sp.CalledProcessError:
            return "build", "Ошибка компиляции"
        args = [0, 173, 911, 1100+19, 1550+37]
        got = invoke(exe, args)[0]
        failures = [f"rate({x})={v}, ожидалось {w}" for x, v, w in zip(args, got, [1,99,0,99,99],
                                                                            strict=True) if v != w]
    text = "Собрано. "+("; ".join(failures) if failures else "5 открытых тестов прошли.")
    if show:
        _, result = inspect([module(c).encode() for c in (OLD, nova)], SPEC,
                            run=True, chains=True, reuse=True)
        text += "\n"+brief(result)
    return ("failed" if failures else "ok"), text


def answer(seat, log, args, tokens):
    arm = ARM[seat]
    lang = "nova" if arm == "report" else arm
    prev = [e["args"] for e in log]
    costs = prices(tokens)
    if not log and args == ["start"]:
        return "start", intro(lang, costs)
    if not log or any(a[0] == "final" for a in prev):
        raise ValueError("closed or not started")
    if args[0] == "read" and len(args) > 1:
        used = sum(costs[k] for e in log if e["status"] == "read" for k in e["args"][1:])
        if not set(args[1:]) <= costs.keys() or used+sum(costs[k] for k in args[1:]) > LIMIT:
            return "denied", f"Отказ. Осталось {LIMIT-used}."
        return "read", "".join(k+"\n"+CLIENTS[k]+"\n" for k in args[1:]).rstrip()
    first = next((a for a in prev if a[0] == "first"), None)
    if len(args) == 2 and args[0] == "first" and not first:
        return feedback(lang, args[1], arm == "report")
    if len(args) == 2 and args[0] == "final" and first:
        return "final", "Сдано"
    raise ValueError("invalid command order")


def main():
    seat, path, *args = sys.argv[1:]
    path = Path(path)
    tokens = token_counter()
    log = json.loads(path.read_text()) if path.exists() else []
    t = time_ns()
    if log and (t-log[0]["end"] > 240*10**9 or len(log) >= 6):
        raise ValueError("budget exhausted")
    status, reply = answer(seat, log, args, tokens)
    if sum(e["tokens"] for e in log)+tokens(reply+"\n") > 2400:
        status, reply = "limit", "Лимит выдачи"
    log.append(dict(start=t, end=time_ns(), args=args, status=status,
                    tokens=tokens(reply+"\n"), sha256=digest(reply+"\n")))
    path.write_text(json.dumps(log, ensure_ascii=False))
    print(reply)


if __name__ == "__main__":
    main()
