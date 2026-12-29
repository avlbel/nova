"""Программы для проверки границы обхода зависимостей B4.

move — ожидается новое совпадение с Python на правой стороне.
keep — сохранить текущий отказ, в том числе уже уточнённую позицию.
accept — сохранить допуск и выдачу C.
"""
from collections.abc import Iterator


def _transition(result: str = "v") -> str:
    return "fn t(a:&mut Array<usize>,v:usize)->usize{return " + result + "}\n"


def _scalar(name: str, result: str) -> str:
    return "fn " + name + "()->usize{return " + result + "}\n"


def _owner(assignment: str, *, name: str = "f", before: str = "", after: str = "") -> str:
    return ("fn " + name + "(x:&mut Array<usize>){\n"
            + before + assignment + "\n" + after + "}\n")


def _bytes(text: str, layout: str) -> bytes:
    if layout == "crlf":
        text = "// Ёжик проверяет порядок вызовов\n" + text
        text = text.replace("\nx[", "\n\tx[").replace("\n", "\r\n")
    return text.encode("utf-8")


def cases() -> Iterator[tuple[str, bytes, str]]:
    # Точные байты guard / later link из dual_more.controls(), включая конец файла.
    original = ("fn choose(a:&mut Array<usize>,v:usize)->usize{return v}\n"
                "fn test(root:&mut Array<usize>, r:&mut Array<usize>){\n"
                "root[choose(&mut root,0)]=choose(&mut r,r.len)\n"
                "}\nfn a()->usize{return b()}\nfn b()->usize{return 0}")
    yield "later-link", original.encode(), "move"

    t = _transition()
    a = _scalar("a", "b()")
    b = _scalar("b", "0")
    suffix = a + b
    left = "x[t(&mut x,0)]"
    forms = {"len": "x.len", "index": "x[0]"}
    for layout in ("lf", "crlf"):
        for form, read in forms.items():
            label = form + "-" + layout + "-"
            rhs = "t(&mut x," + read + ")"
            both = left + "=" + rhs
            f = _owner(both)
            full = t + f
            # Вторая функция проверяет другую форму чтения.
            second = "x[0]" if form == "len" else "x.len"
            other = left + "=t(&mut x," + second + ")"
            g = _owner(other, name="g")

            for body, result in (("valid", "0"), ("bad", "false")):
                leaf = _scalar("b", result)
                chain = a + leaf
                # Суффикс не нужен для проверки f даже при ошибке в последнем теле.
                # В остальных случаях первая ссылка вперёд находится в префиксе.
                for name, program, expected in (
                    ("suffix", full + chain, "move"),
                    ("suffix-chain", full + _scalar("z", "a()") + chain, "move"),
                    ("prefix-contained", chain + full, "keep"),
                    ("prefix-crossing", a + full + leaf, "keep"),
                    ("before", t + _owner(both, before="let q=b()\n") + leaf, "keep"),
                    ("before-chain", t + _owner(both, before="let q=a()\n") + chain, "keep"),
                    ("after", t + _owner(both, after="let q=b()\n") + leaf, "keep"),
                    ("after-chain", t + _owner(both, after="let q=a()\n") + chain, "keep"),
                    ("after-branch", t + _owner(both, after="if false { let q=b() }\n") + leaf, "keep"),
                    ("through-t", _transition("b()") + f + leaf, "keep"),
                    ("through-t-chain", _transition("a()") + f + chain, "keep"),
                    ("late-t", f + _transition(result), "keep"),
                ):
                    yield label + name + "-" + body, _bytes(program, layout), expected

            # Два кандидата. Суффиксы меток описывают обе записи answers по порядку.
            # Снаружи виден только первый отказ. Граница может попасть между телами.
            for name, program, expected in (
                ("two-move-keep", full + _owner(other, name="g", after="let q=b()\n") + b, "move"),
                ("two-move-keep-between", full + a + g + b, "move"),
                ("two-move-move", full + g + suffix, "move"),
                ("two-keep-keep", t + _owner(both, after="let q=b()\n") + g + b, "keep"),
                ("no-forward", full, "keep"),
                ("backward", b + t + _owner(both, after="let q=b()\n") + a, "keep"),
                ("cycle-suffix", full + a + _scalar("b", "a()"), "keep"),
                ("cycle-self", full + _scalar("b", "b()"), "keep"),
                ("cycle-prefix", a + _scalar("b", "a()") + full, "keep"),
                ("only-right", t + _owner("x[0]=" + rhs) + suffix, "keep"),
                ("extended-right", t + _owner(both + "+0") + suffix, "keep"),
                ("prior-error", t + _owner(both, before="let q=false+1\n") + suffix, "keep"),
                ("prior-good", t + _owner(both, before="x[0]=0\n") + suffix, "move"),
                ("nested", t + _owner("if true {\n" + both + "\n}") + suffix, "move"),
            ):
                yield label + name, _bytes(program, layout), expected

        # Эти случаи не зависят от формы чтения.
        for name, program, expected in (
            ("only-left", t + _owner(left + "=0") + suffix, "keep"),
            ("bad-index", t + _owner(left + "=t(&mut x,x[false])") + suffix, "keep"),
            ("unknown", t + _owner(left + "=missing()") + suffix, "keep"),
            ("simple", t + _owner("x[0]=0") + suffix, "accept"),
            ("plain-call", t + _owner("x[0]=t(&mut x,0)") + suffix, "accept"),
            ("forward", t + _owner("x[0]=t(&mut x,0)", after="let q=a()\n") + suffix, "accept"),
        ):
            yield "control-" + layout + "-" + name, _bytes(program, layout), expected
