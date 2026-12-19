"""Participant terminal. No grading code is used for feedback."""
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import time_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.batch.review import Cost, brief, compile_one, inspect, observe
from nova01 import Error
from trials.repair.play import token_counter
from trials.pick.case import (SEATS, COMMANDS, SECONDS, OUT_LIMIT, COST_LIMIT,
                              branches, body, contract, digest, module, packet, parse, prices, targets)


def public(m, code):
    try:
        parse(m, code)
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/"test"
            cost = Cost()
            compile_one(exe, module(m, code), ["left", "right"], cost)
            wrong = []
            for i, (name, (x, _, new)) in enumerate(targets(m).items()):
                actual, = observe(exe, i, range(x,x+1), cost)
                if actual != new:
                    wrong.append(f"{name}({x})={actual}, нужно {new}")
            return " ".join(wrong) if wrong else "ok"
    except (Error, sp.CalledProcessError):
        return "ошибка компиляции"
    except ValueError:
        return "ошибка формата"


def summary(m, code):
    try:
        parse(m, code)
    except ValueError:
        return f"{m} неверный формат"
    _, result = inspect([module(m,v).encode() for v in (branches(m), code)], contract(m),
                        run=True, chains=True, reuse=True)
    return m+" "+brief(result)


def submitted(order, log, stage):
    first = next((e["args"][1:] for e in log if e["status"] == "first"), None)
    if first is None:
        return {}
    if stage == "first":
        return dict(zip(order, first, strict=True))
    final = next((e["args"][1:] for e in log if e["status"] == "final"), None)
    if final is None:
        return {}
    if final == ["same"]:
        final *= 3
    return {m:(v if w == "same" else w) for m,v,w in zip(order, first, final, strict=True)}


def answer(seat, log, args, tokens):
    _, order, arm = SEATS[seat]
    fees = prices(tokens)
    if not log and args == ["start"]:
        return "start", packet(order, fees), 0
    if not log or log[-1]["status"] == "final":
        raise ValueError("not open")
    used = sum(e["read"] for e in log)
    used_reports = {m for e in log if e["status"] == "report" for m in e["args"][1:]}
    first = submitted(order, log, "first")
    op, fields = args[0], args[1:]
    if op == "read" and len(fields) >= 2 and fields[0] in fees:
        m, *keys = fields
        if set(keys) <= fees[m].keys():
            amount = sum(fees[m][k] for k in keys)
            if amount+used > COST_LIMIT:
                return "denied", f"Не хватит. Осталось {COST_LIMIT-used}.", 0
            return "read", "".join(body(m,k) for k in keys).rstrip(), amount
    if op == "first" and len(fields) == 3 and not first:
        pairs = list(zip(order, fields, strict=True))
        lines = [m+" "+public(m,v) for m,v in pairs]
        if arm == "always":
            lines.extend(summary(m,v) for m,v in pairs)
        elif arm == "ask":
            lines.append("Можно получить сводку по первой сдаче: report A B C или подмножество. "
                         "По разу на модуль, выдача входит в общий бюджет.")
        lines.append(f"Чтений осталось {COST_LIMIT-used} токенов. Затем final same для всех "
                     f"или final с тремя аргументами в порядке {order}, same сохраняет блок.")
        return "first", "\n".join(lines), 0
    if (op == "report" and first and arm == "ask" and fields and len(fields) == len(set(fields))
            and set(fields) <= first.keys()-used_reports):
        return "report", "\n".join(summary(m, first[m]) for m in fields), 0
    if op == "final" and first and (len(fields) == 3 or fields == ["same"]):
        return "final", "Сдано", 0
    return "denied", "Проверь команду, порядок, число аргументов и имена.", 0


def main():
    seat, path, *args = sys.argv[1:]
    path = Path(path)
    log = json.loads(path.read_text()) if path.exists() else []
    tokens = token_counter()
    start = time_ns()
    if log and (start-log[0]["end"] > SECONDS*10**9 or len(log) >= COMMANDS):
        raise SystemExit("Лимит времени или команд")
    status, reply, read = answer(seat, log, args, tokens)
    if sum(e["tokens"] for e in log)+tokens(reply+"\n") > OUT_LIMIT:
        status, reply, read = "limit", "Лимит выдачи", 0
    log.append(dict(start=start, end=time_ns(), args=args, status=status, read=read,
                    tokens=tokens(reply+"\n"), sha256=digest(reply+"\n")))
    path.write_text(json.dumps(log, ensure_ascii=False))
    print(reply)


if __name__ == "__main__":
    main()
