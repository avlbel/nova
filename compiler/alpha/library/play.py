"""Visible A8 terminal. Run only from a new copy with its own logs and kit."""
from hashlib import sha256
import json
from pathlib import Path
import random
import subprocess as sp
import sys
import time

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parent / "clients"
if not (ROOT / "send.py").is_file():
    sys.path.insert(0, str(LAB))
from send import RULES, TASKS

PROMPT = ("Независимый участник опыта №XX. Доступен только терминал задания. "
          "В /workspace выполни через exec_command команду python3 -BS work/alpha32/play.py XX read "
          "и следуй ответу. Никаких иных действий, файлов, агентов или источников. "
          "Анонимный технический протокол и решения сохраняются в Nova. В финале одно слово «готово».")
COMMAND = "python3 -BS work/alpha32/play.py"
HINT = "Готовая decimal(n, &mut out) выводит usize без LF. Можно подключить через --decimal.\n"
QUESTIONS = {
    "N": TASKS["N"],
    "W": "Сосчитай байты LF (10), слова и все байты. Слово — максимальная непустая "
         "последовательность байтов вне множества {9,10,11,12,13,32}. Напечатай только эти "
         "три числа в указанном порядке десятичными цифрами ASCII без ведущих нулей, "
         "по одному пробелу (32) между числами и один LF в конце. Для пустого ввода все числа 0.",
}


def digest(b):
    return sha256(b).hexdigest()


def seats():
    order = [(name, rep, mode) for name in QUESTIONS for rep in range(1, 7)
             for mode in ("hand", "library")]
    random.Random(31131).shuffle(order)
    return {f"{i:02}": row for i, row in enumerate(order, 1)}


def command(seat, source=None, use=False):
    if source is None:
        return f"{COMMAND} {seat} read"
    flag = " --decimal" if use else ""
    return f"{COMMAND} {seat} put{flag} <<'NOVA'\n{source}NOVA"


def card(seat):
    task, _, mode = seats()[seat]
    lib = mode == "library"
    example = (ROOT / "card.nova" if (ROOT / "card.nova").exists() else LAB / "card.nova")
    return (QUESTIONS[task] + "\n" + RULES + "\n" + (HINT if lib else "")
            + example.read_text(encoding="utf-8") + "\n"
            "Только одна команда для сдачи целого исходника, замени многоточие.\n"
            + command(seat, "...\n", lib) + "\n"
            "При успехе немедленно закончи. При отказе исправь и повтори эту команду "
            "с полным исходником. Всего не более трёх сдач. Другие команды запрещены.\n")


def unit(src, use):
    return src + (b"\n" + (ROOT / "decimal.nova").read_bytes() if use else b"")


def reply(kit, src, use, attempt):
    p = sp.run([kit / "bin/nova-stream", "--check", "-"], input=unit(src, use),
               capture_output=True, timeout=30)
    assert p.returncode in (0, 2) and not p.stdout
    if not p.returncode:
        assert not p.stderr
        return "Принято. Заверши.\n"
    json.loads(p.stderr)
    return p.stderr.decode() + ("Исправь и повтори.\n" if attempt < 3 else "Лимит. Заверши.\n")


def main():
    before = time.monotonic_ns()
    _, seat, action, *options = sys.argv
    assert seat in seats() and options in ([], ["--decimal"])
    use = bool(options)
    path = ROOT / "logs" / (seat + ".jsonl")
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    if not rows:
        assert action == "read" and not use
        source = None
        answer = card(seat)
    else:
        assert action == "put" and len(rows) <= 3 and not rows[-1]["answer"].endswith("Заверши.\n")
        assert not use or seats()[seat][2] == "library"
        raw = sys.stdin.buffer.read()
        source = raw.decode("utf-8")
        assert source.endswith("\n") and "\nNOVA\n" not in source
        answer = reply(ROOT / "kit", raw, use, len(rows))
    row = dict(seat=seat, index=len(rows), source=source, answer=answer,
               use=use, start=before, end=time.monotonic_ns())
    with path.open("a", encoding="utf-8") as f:
        print(json.dumps(row, ensure_ascii=False), file=f)
    print(answer, end="")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
