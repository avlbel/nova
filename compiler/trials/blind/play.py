"""Participant terminal. One fresh session per seat, no hidden grading here."""

from functools import lru_cache
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import time_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.batch.review import Cost, Failure, compile_one, observe
from impact.why.explain import TraceCompiler, report
from impact.why.callers import scope
from trials.blind.case import SEATS, LIMIT, BUDGET, COMMANDS, SECONDS, card, digest, lookup, module
from trials.repair.play import token_counter

PUBLIC = (0, 1, 7, 23, 24, 511, 512, 4095)


def sample(m, x):
    if m == "A":
        return x // 512 * 512 + x % 8 + 32768
    if m == "B":
        return 37 * x + 9
    if m == "C":
        return (x + 23) // 24 * 24
    return x + 4096


@lru_cache(maxsize=None)
def public(m, code):
    try:
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "test"
            cost = Cost()
            compile_one(exe, module(m, code), ["rule"], cost)
            for x in PUBLIC:
                got = observe(exe, 0, range(x, x + 1), cost)[0]
                if got != sample(m, x):
                    return f"ошибка rule({x})"
            return "ok"
    except (ValueError, sp.CalledProcessError, Failure):
        return "ошибка формата или сборки"


def first_example(c):
    checks = report(c, "rule")["checks"]
    if not checks:
        return "В rule нет арифметических проверок в C."
    for row in checks:
        if row["evidence"] == "witness":
            value = "MAX" if row["input"] == LIMIT else str(row["input"])
            return f"При x={value} первая остановка rule в {row['at']} на {row['op']} ({row['reason']})."
    return "Проверки в C есть. Примера первой остановки нет."


def bounds_advice(c, closed):
    info = scope(c, "rule", closed=closed)
    hi = info["internal_hi"]
    if hi is None or hi == LIMIT:
        return "По местам вызова сузить вход не удалось."
    text = f"По всем {len(info['sites'])} внутренним вызовам x≤{hi}."
    if not closed:
        return text + " API открыт. Ограничивать вход по внутренним клиентам нельзя."
    modulus = 1 << hi.bit_length()
    if modulus <= LIMIT:
        text += f" В заданной области x % {modulus} сохраняет x. За её пределами поведение может измениться."
    return text


def feedback(m, code, arm):
    if arm == "tests":
        return ""
    try:
        compiler = TraceCompiler(module(m, code))
        compiler.build(True)
        text = first_example(compiler)
        if arm == "scope":
            text += "\n" + bounds_advice(compiler, m != "D")
        return text
    except ValueError:
        return "Анализ недоступен."


def submitted(log, stage):
    found = {e["status"]: e["args"][1] for e in log if e["status"] in ("first", "final")}
    candidate = found.get(stage)
    if stage == "final" and candidate == "same":
        return found.get("first")
    return candidate


def answer(seat, log, args, tokens):
    _, _, m, arm = SEATS[seat]
    if not log and args == ["start"]:
        return "start", card(m), 0, 0
    if not log or submitted(log, "final") is not None:
        raise ValueError("closed or not started")
    first = submitted(log, "first")
    op, *fields = args or [""]
    if op in ("read", "find"):
        left = BUDGET - sum(e["charge"] for e in log)
        try:
            text = lookup(m, op, fields)
        except ValueError:
            return "denied", "Проверь имена.", 0, 0
        n = tokens(text)
        if n > left:
            return "denied", f"Не хватит. Осталось {left}.", 0, 0
        return op, text + f"осталось {left - n}", n, 0
    if op == "first" and len(fields) == 1 and first is None:
        line = public(m, fields[0])
        extra = feedback(m, fields[0], arm)
        text = line + ("\n" + extra if extra else "")
        return op, text, 0, tokens(text + "\n") - tokens(line + "\n")
    if op == "final" and len(fields) == 2 and first is not None:
        code = first if fields[0] == "same" else fields[0]
        return op, public(m, code) + "\nСдано.", 0, 0
    return "denied", "Проверь команду, порядок и число аргументов.", 0, 0


def main():
    seat, filename, *args = sys.argv[1:]
    path = Path(filename)
    log = json.loads(path.read_text()) if path.exists() else []
    tokens = token_counter()
    start = time_ns()
    if log and (start - log[0]["end"] > SECONDS * 10**9 or len(log) >= COMMANDS):
        raise SystemExit("Лимит времени или команд")
    status, text, n, extra = answer(seat, log, args, tokens)
    log.append(
        dict(
            start=start,
            end=time_ns(),
            args=args,
            status=status,
            charge=n,
            feedback=extra,
            tokens=tokens(text + "\n"),
            sha256=digest(text + "\n"),
        )
    )
    path.write_text(json.dumps(log, ensure_ascii=False))
    print(text)


if __name__ == "__main__":
    main()
