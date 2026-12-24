"""Exact per-pass capacities and independent labels for the bounded sweep."""

from index_cases import LIMIT, cases, cli, lengths, path, pressure, tokens


def reserve(events, transfers):
    h = (events - 1).bit_length() if events else 0
    return events * (h + 1) + 3 * h * transfers


def shapes():
    for call, answer in path.bounds():
        if answer == LIMIT:
            continue
        text, _, _, rows, output, _ = call
        if "let t=v" in text:
            k = text.count("let b=v")
            yield text, rows, output, k + 2, k + 1, answer
        else:
            yield text, rows, output, 3, 1, answer
    for length in (*lengths(), 2, 3, 4, 14, 15, 16, 30, 31, 32, 126, 127, 128):
        yield cli.chain(length), length + 4, 1, length + 1, length, ("ok", ("z",))
    for text, _, rows, out, _, answer in pressure():
        copies = text.count("=late")
        yield text, rows, out, out + 2 + copies, out, answer

    # Zero, one and two reachable events. The dead suffix still has to type check.
    head = "fn f(z:&i32)->&i32{\nlet v=Array<i32>()\n"
    body = ["let r=&v[0]", "let q=r"]
    for k in range(3):
        prefix = "\n".join([*body[:k], "return z", *body[k:]])
        text = head + prefix + "\nif false{let b=v}}"
        answer = ("E_TYPE", f"{4+k}:1", "unreachable statement", ())
        assert cases.full(text) == answer
        yield text, 6, 1, k, 0, answer


def bounds():
    for text, rows, out, events, moves, answer in shapes():
        n = len(tokens(text))
        cost = reserve(events, moves)
        assert cost <= 16 * n
        call = (text, n, n, rows, out, cost, 2 * events)
        yield call, answer
        for column in (1, 3, 4, 5, 6):
            if call[column]:
                short = list(call)
                short[column] -= 1
                yield tuple(short), LIMIT
        if cost:
            yield (*call[:5], 0, call[6]), LIMIT


def mixed():
    # Several unequal groups with declarations and reads interleaved.
    for width in (1, 2, 3, 4, 7, 8, 9, 15, 16, 17, 63, 64, 65, 127, 128, 129):
        for mode in range(6):
            body = ["fn f(z:&i32,flag:bool)->&i32{"]
            for i in range(width):
                body.extend([f"let v{i}=Array<i32>()", f"let r{i}=&v{i}[0]", f"let q{i}=r{i}"])
            body.append("if flag{")
            for i in reversed(range(width)):
                body.append(f"let t{i}=v{i}")
                if mode == 4:
                    body.append(f"if true{{let d{i}=q{i}}}else{{let d{i}=r{i}}}")
            if mode == 2:
                body.append("return z")
            body.append("}else{")
            for i in range(width):
                if i % 3 == 0:
                    body.append(f"let a{i}=r{i}")
                if mode in (1, 3, 5) and i != width - 1:
                    body.append(f"let b{i}=v{i}")
            body.append("}")
            if mode != 0:
                for i in range(width):
                    if mode == 1:
                        body.append(f"let c{i}=v{i}")
                    elif mode == 5:
                        body.append(f"if flag{{return z\nlet c{i}=r{i}}}")
                    else:
                        body.append(f"let c{i}=q{i}")
                if mode != 1:
                    body.append(f"let last=r{width-1}")
            body.append("return z}")
            text = "\n".join(body)
            yield "mixed", text, cases.full(text)
