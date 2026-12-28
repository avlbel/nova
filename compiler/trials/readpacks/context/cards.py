"""Reproduce the exact review prompts from the paired versions in Git."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from control import control
from history import _git
from reader import encode

PROMPT = ("Вы независимый участник эксперимента. Выполните ровно одну команду "
          "`cat /workspace/work/nova-6h-2810/cues/p00` через functions.exec с "
          "max_output_tokens:10000 и выведите весь output через text. Другие команды, "
          "программы, инструменты и обработка данных скриптами запрещены. "
          "Прочтите карточку и ответьте только запрошенным JSON.")
TASKS = {
    "A": (2, ("if t.form != 0 || (!extended", "if !scalar_shape(")),
    "B": (13, ("if x.kind == 4 && p.rank == 1", "if x.kind == 11 {")),
}
INFO = {
    "blocks": "После списка путей и размеров блоки двух файлов. a — старая версия, b — новая.",
    "unified": "Сначала старая версия, затем unified diff. Строки с минусом удалить, с плюсом добавить, с пробелом оставить.",
    "rcs": "Сначала старая версия, затем команды diff -n. dN K удаляет K строк с N-й, aN K добавляет следующие K строк после N-й. Номера старой версии с 1.",
}
INTRO = """Два независимых файла Nova. Для привязки следующей правки восстановите контекст в НОВОЙ версии каждого файла.
Даны два префикса строк на файл. Для каждого найдите единственную строку, начинающуюся после отступа с этого префикса, и выпишите ДВЕ непосредственно ПРЕДЫДУЩИЕ строки новой версии в исходном порядке. Саму найденную строку не включайте. Уберите только отступы и конечные пробелы, пустая строка считается.
Ответьте одним JSON-объектом {"A":["...","...","...","..."],"B":["...","...","...","..."]}. В каждом списке сначала две строки к первому префиксу, затем две ко второму. Никаких пояснений или разметки."""


def seats():
    setups = [(i, "AB" if i%2 == 0 else "BA", mode) for i in range(4) for mode in INFO]
    Random(201826).shuffle(setups)
    return {f"p{i:02d}":setup for i, setup in enumerate(setups)}


def material():
    with (ROOT/"aligned.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    panels, correct = {}, {}
    for task, (idx, targets) in TASKS.items():
        row = rows[idx]
        old, new = json.loads(row["paths"])
        a, b = [_git("show", row[k]+":"+old[4:]) for k in ("base", "episode")]
        assert [sha256(s).hexdigest() for s in (a,b)] == row["blobs"].split()
        lines = b.decode().split("\n")
        correct[task] = []
        for target in targets:
            pos, = [i for i,line in enumerate(lines) if line.lstrip().startswith(target)]
            assert pos >= 2
            correct[task].extend(line.strip() for line in lines[pos-2:pos])
        pair = [(old,a), (new,b)]
        unified = control(pair)[1][1]
        with TemporaryDirectory() as work:
            for name, body in zip(("a","b"), (a,b)):
                (Path(work)/name).write_bytes(body)
            proc = sp.run(["diff", "-n", "--", "a", "b"], cwd=work, capture_output=True,
                          env={"LC_ALL":"C"})
            assert proc.returncode == 1 and not proc.stderr
        prefix = f"Файл {task}. Префиксы по порядку\n"+"\n".join(targets)+"\n"
        for mode, body in [("blocks", encode(pair,align=True)),
                           ("rcs", a+b"\n=== diff -n ===\n"+proc.stdout),
                           ("unified", a+b"\n=== diff -u ===\n"+unified)]:
            panels[task, mode] = prefix+body.decode()
    return panels, correct


def cards():
    panels, correct = material()
    result = {}
    for name, (_, order, mode) in seats().items():
        result[name] = "\n\n".join([INTRO,INFO[mode],*(panels[t,mode] for t in order)])
    return result, correct


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    prompts, _ = cards()
    seal = {k:sha256(t.encode()).hexdigest() for k,t in prompts.items()}
    path = Path(__file__).with_name("cards.json")
    if args.new:
        for name, text in prompts.items():
            with (args.new/name).open("xb") as f:
                f.write(text.encode())
        with path.open("x") as f:
            json.dump(seal, f, indent=2)
            f.write("\n")
    assert seal == json.loads(path.read_text())
    print("verified", len(seal), "prompts")
