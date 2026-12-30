"""Независимые ответы для байтовых утилит A1. Python 3.10+, GNU wc для сверки."""
from itertools import chain, product
import os
import subprocess


def expected(name: str, data: bytes) -> bytes:
    if name == "wc":
        # bytes.split() распознаёт именно HT, LF, VT, FF, CR и пробел.
        counts = data.count(b"\n"), len(data.split()), len(data)
        return b"%d %d %d\n" % counts
    if name == "crlf":
        # Один проход замены. В частности, CR CR LF даёт CR LF.
        return data.replace(b"\r\n", b"\n")
    raise ValueError(name)


# Вход, ожидаемый ответ wc и ожидаемые байты crlf заданы вручную.
# Одни и те же тесты доступны и драйверу, и отдельной проверке модели.
def _examples():
    yield "empty", b"", b"0 0 0\n", b""
    yield "lf", b"\n", b"1 0 1\n", b"\n"
    yield "cr", b"\r", b"0 0 1\n", b"\r"
    yield "crlf", b"\r\n", b"1 0 2\n", b"\n"
    yield "overlap", b"\r\r\n\r\n\r", b"2 0 6\n", b"\r\n\n\r"
    yield "mixed", b"x\ry\r\nz\nu\r", b"2 4 9\n", b"x\ry\nz\nu\r"
    spaces = b"\t\n\v\f\r "
    yield "spaces", spaces, b"1 0 6\n", spaces
    words = b"a\tb\nc\vd\fe\rf g"
    yield "separators", words, b"1 7 13\n", words
    binary = b"\x00\xff \x80\x1c\x1d\x1e\x1f\x7f\xa0a"
    yield "binary", binary, b"0 2 11\n", binary
    # При шести разделителях эти последовательности UTF-8 остаются в слове.
    unicode_spaces = "!\u00a0Z\u2007x\u202fY\u2060z".encode("utf-8")
    yield "unicode", unicode_spaces, b"0 1 16\n", unicode_spaces
    yield "partial", b"one  two", b"0 2 8\n", b"one  two"
    yield "nine", b"a\n" * 9, b"9 9 18\n", b"a\n" * 9
    yield "ten", b"a\n" * 10, b"10 10 20\n", b"a\n" * 10
    yield "many", b"x\r\n" * 10000, b"10000 10000 30000\n", b"x\n" * 10000
    octets = bytes(range(256))
    yield "alphabet", octets, b"1 3 256\n", octets


def cases():
    """26 отдельных входов. Выдавать по одному, без списка процессов или ответов."""
    for label, data, _, _ in _examples():
        yield label, data
    for n in (4095, 4096, 4097):
        yield f"word-{n}", b"a" * n
        yield f"split-{n}", b"x" * (n - 1) + b"\r\n\xff"
    yield "pending-eof", b"x" * 4095 + b"\r" * 4097
    # При блоке 4096 второй вызов feed должен вернуть 4097 байтов.
    yield "pending-full", b"\r" * 4096 + b"\x00" * 4096
    yield "split-utf8", b"a" * 4095 + "🌿".encode("utf-8") + b"\r\n\xc0\x80"
    yield "long-line", b"AB\x00\xff" * 16385 + b" end"
    yield "pairs", b"".join(bytes(pair) for pair in product(range(256), repeat=2))


def long_cases():
    """Больше 8 МиБ. Каждая граница 4096 до последнего хвоста разрезает CRLF."""
    chunk = b"\n" + b"\x00\xff" * 2047 + b"\r"
    yield "over-8m", chunk * 2048 + b"\n\x80\r"


def gnu_wc(data: bytes, *, posix: bool = True) -> bytes:
    """Сохранить порядок и сами числа GNU wc, нормализовать только пробелы."""
    # GNU wc 9.7 даже при LC_ALL=C может считать байт 0xa0 пробелом.
    env = dict(os.environ, LC_ALL="C")
    if posix:
        env["POSIXLY_CORRECT"] = "1"
    else:
        env.pop("POSIXLY_CORRECT", None)
    p = subprocess.run(["wc", "--lines", "--words", "--bytes"], input=data,
                       capture_output=True, env=env,
                       timeout=30, check=True)
    fields = p.stdout.split()
    if p.stderr or len(fields) != 3 or not all(v.isdigit() for v in fields):
        raise AssertionError((p.stdout, p.stderr))
    return b" ".join(fields) + b"\n"


def verify():
    version = subprocess.check_output(["wc", "--version"], env=dict(os.environ, LC_ALL="C"),
                                      timeout=10).splitlines()[0]
    if b"GNU coreutils" not in version:
        raise RuntimeError(version)
    for label, data, counts, output in _examples():
        if expected("wc", data) != counts or expected("crlf", data) != output:
            raise AssertionError(label)
    seen = set()
    differences = []
    for label, data in chain(cases(), long_cases()):
        counts = expected("wc", data)
        if label in seen or counts != gnu_wc(data):
            raise AssertionError(label)
        plain = gnu_wc(data, posix=False)
        if counts != plain:
            differences.append((label, counts.strip().decode("ascii"), plain.strip().decode("ascii")))
        seen.add(label)
        if label == "over-8m":
            if counts != b"2049 2049 8388611\n":
                raise AssertionError(label)
            unit = b"\x00\xff" * 2047 + b"\n"
            if expected("crlf", data) != b"\n" + unit * 2048 + b"\x80\r":
                raise AssertionError(label)
    if len(seen) != 27 or "over-8m" not in seen:
        raise AssertionError(seen)
    print(version.decode("ascii"), "LC_ALL=C POSIXLY_CORRECT=1", len(seen), "ok")
    for label, model, plain in differences:
        print(label, "model", model, "GNU without POSIXLY_CORRECT", plain)


if __name__ == "__main__":
    verify()
