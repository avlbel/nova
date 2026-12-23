"""Small command terminal. Link or copy next to the private session logs."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import monotonic_ns

from tasks import FUNCTIONS, screen, seats

HERE = Path(__file__).resolve().parent
COMP = HERE.parents[1]
sys.path.insert(0, str(COMP))
from syntax01 import Parser  # noqa: E402

PUBLIC = {
    "A": [("61", 1, 3), ("61", 0, 1), ("03", 1, 0), ("76", 0, 3)],
    "B": [("171", 1, 2), ("171", 0, 0), ("712", 0, 1), ("1127", 1, 5)],
    "C": [("43", 1, 0), ("43", 0, 7), ("31", 1, 2), ("375", 0, 6)],
    "D": [("536", 1, 3), ("16", 1, 1), ("16", 0, 0), ("524", 0, 6)],
}
COMMON = """
#include <stdio.h>
#include <stdbool.h>
#include <stddef.h>
size_t fn_apply(size_t,size_t,bool);
"""


def nova(source, path):
    src = path / "answer.nova"
    src.write_text(source)
    parts = [x for x, _ in Parser(source).items if x]
    header = FUNCTIONS["A"].splitlines()[0]
    required = [x for x, _ in Parser(header).items if x and x != "\n"]
    if (
        parts[: len(required)] != required
        or parts.count("fn") != 1
        or len(source) > 8000
    ):
        return "Проверь сигнатуру или формат функции."
    for tok in parts:
        if tok in (
            "struct",
            "entity",
            "String",
            "Array",
            "Store",
            "Pool",
            "main",
        ) or tok.startswith('"'):
            return "Разрешены только скалярные операции."
    return (
        sp.run(
            [
                sys.executable,
                "-S",
                str(COMP / "nova01.py"),
                "--library",
                "--emit-c",
                src,
                "-o",
                path / "answer.c",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        .stderr.replace(str(src), "answer.nova")
        .strip()
    )


def check(task, source):
    tests = [("", 0, 0), ("", 1, 0)] + PUBLIC[task]
    calls = "".join(
        f'printf("%zu\\n",fn_apply({int(s[::-1] or "0", 8)},{len(s)},{f}));\n'
        for s, f, _ in tests
    )
    try:
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            msg = nova(source, path)
            if msg:
                return "Сборка: " + msg[:320]
            (path / "run.c").write_text(
                COMMON + "int main(void){\n" + calls + "return 0;}\n"
            )
            sp.run(
                ["gcc", "-O2", "answer.c", "run.c", "-o", "run"],
                cwd=path,
                check=True,
                capture_output=True,
                timeout=10,
            )
            run = sp.run(["./run"], cwd=path, capture_output=True, text=True, timeout=2)
            if run.returncode:
                return "Остановка: " + run.stderr[:180]
            values = list(map(int, run.stdout.split()))
            for (s, f, y), x in zip(tests, values, strict=True):
                if x != y:
                    return f"Цифры по порядку чтения {s!r}, live={bool(f)}. Нужно {y}, получено {x}."
    except (sp.SubprocessError, ValueError):
        return "Сбой сборки или исполнения."
    return ""


def respond(seat, round_no, body):
    if not round_no:
        return screen(seat), True
    error = check(seats()[seat][1], body)
    retry = bool(error) and round_no == 1
    return (
        (error or "Открытые тесты прошли.")
        + (" Разрешён повтор.\n" if retry else " Конец.\n")
    ), retry


def main():
    seat, command = sys.argv[1:]
    log = Path(sys.argv[0]).absolute().parent / (seat + ".jsonl")
    rows = log.read_text().splitlines() if log.exists() else []
    assert seat in seats() and command == ("send" if rows else "show")
    assert not rows or json.loads(rows[-1])["more"]
    body = sys.stdin.read() if rows else ""
    start = monotonic_ns()
    report, more = respond(seat, len(rows), body)
    data = dict(
        command=command,
        body=body,
        report=report,
        more=more,
        start=start,
        end=monotonic_ns(),
    )
    with log.open("a") as out:
        print(json.dumps(data, ensure_ascii=False), file=out)
    print(report, end="")


if __name__ == "__main__":
    main()
