"""Независимые входы для проверки координат B4. Разметки ошибок здесь нет."""


def cases():
    from itertools import product

    methods = ("push", "remove", "truncate")
    default = ("dst", "src", "tmp")

    def program(stmt, names=default, *, elem="usize", local=False):
        x, y, z = names
        first = "" if local else f"{x}:&mut Array<usize>,"
        init = f"var {x}=Array<usize>()\n\t" if local else ""
        code = (
            "// Счётчик ёмкости\n"
            f"fn keep(a:&mut Array<{elem}>,v:usize)->usize{{return v}}\n"
            f"fn view(a:&Array<{elem}>,v:usize)->usize{{return v}}\n"
            "fn step(a:&mut Array<usize>)->usize{return a.len}\n"
            f"fn probe({first}{y}:&mut Array<{elem}>,{z}:&mut Array<usize>,n:usize){{\n"
            f"\t{init}{stmt}\n}}\n"
        )
        return code.replace("\n", "\r\n").encode()

    # Имена разной длины, общий префикс, совпадение имён с методами.
    # Скобки вокруг получателя, имени метода и всего вызова независимы от типа.
    forms = (
        (("a", "reserve", "buf"), "{y}.{m}"),
        (("front_1", "front_12", "front_123"), "({y}.{m})"),
        (("push", "remove", "truncate"), "(({y}).{m})"),
        (("out", "q", "aux"), "((({y}))).{m}"),
    )
    for (names, form), outer, inner in product(forms, methods, methods):
        x, y, z = names
        head = form.format(y=y, m=inner)
        for arg in ("n", f"({y}).len+n", f"step((&mut ({x})))",
                    f"keep(&mut {z},(({z}))[{x}.len])", f"step(&mut {y})"):
            stmt = (f"({x}.{outer})((keep)((&mut ({y})), // ещё один вызов\n"
                    f"\t\t({head}({arg}))))")
            yield "spelling", program(stmt, names)

    loans = ("keep(&mut src,", "view(&src,")
    # Первый и второй операнды меняются местами. У вызова справа
    # может быть собственный заём того же массива, что и у внешнего.
    rivals = ("step(&mut dst)", "keep(&mut tmp,(tmp).len)", "src[step(&mut tmp)]")
    leaves = ("n", "(src).len", "step(&mut tmp)", "step(&mut src)",
              "src[step(&mut dst)]", "view(&tmp,step(&mut tmp))",
              "keep(&mut tmp,src[tmp.len])", "keep(&mut tmp,dst[n])")
    for loan, rival, arg in product(loans, rivals, leaves):
        nested = f"((src).remove)({arg})"
        for left, right in ((nested, rival), (rival, nested)):
            yield "order", program(f"dst.push({loan}{left}+{right}))")

    # Два вложенных метода с совпадающими или разными получателями.
    for loan, base, inner, arg in product(loans, ("dst", "src", "tmp"), methods,
                                         ("n", "step(&mut dst)", "src.len", "step(&mut tmp)")):
        body = f"(src.push)(keep(&mut tmp,(({base}).{inner})({arg})))"
        yield "nested", program(f"(dst).truncate({loan}{body}))")

    # Неверная сигнатура, лишний аргумент, неизвестное имя или тип могут
    # проявиться как до проверки получателя, так и внутри её аргумента.
    wrong = ("false", "-1", "18446744073709551616", "absent", "absent(n)",
             "step(&tmp)", "src.skip(n)", "src.remove(n,n)", "keep(&mut tmp,false)", "n.len")
    for loan, err, leaf in product(loans, wrong, ("n", "step(&mut dst)")):
        for expr in (f"{err}+(src.push)({leaf})", f"(src.push)({err}+{leaf})"):
            yield "precedence", program(f"dst.remove({loan}{expr}))")

    for (elem, value), loan, inner in product((("bool", "true"), ("i32", "-1")), loans, methods):
        for arg in (value, "n", "step(&mut dst)"):
            yield "element", program(f"dst.push({loan}(src.{inner})({arg})))", elem=elem)

    # Завершение займа до следующего обращения, параметр и локальный владелец.
    valid = ("keep(&mut src,dst.len)+step(&mut src)", "view(&src,src.len)+step(&mut src)",
             "step(&mut tmp)+keep(&mut tmp,n)", "view(&dst,view(&dst,dst.len))",
             "keep(&mut src,step(&mut tmp))+keep(&mut tmp,src.len)",
             "dst.len", "n")
    for method, local, arg in product(methods, (False, True), valid):
        yield "release", program(f"dst.push(n)\n\t(dst.{method})({arg})\n\tdst.push(0)", local=local)

    # Размер аргумента внешнего метода. keep(&mut src,E) добавляет 4 узла,
    # (src.remove)(E) ещё 3, E+step(&mut dst) ещё 5. Каждое 0+ добавляет 2.
    shapes = (("keep(&mut src,{})", 4),
              ("keep(&mut src,(src.remove)({}))", 7),
              ("keep(&mut src,(src.remove)({}+step(&mut dst)))", 12))
    for size, method, (shape, extra) in product((255, 256, 257), methods, shapes):
        room = size - extra
        leaf = "n" if room % 2 else "tmp.len"
        pad = (room - 1) // 2
        for expr in ("0+" * pad + shape.format(leaf), shape.format(leaf + "+0" * pad)):
            yield f"nodes-{size}", program(f"dst.{method}({expr})")
