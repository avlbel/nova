"""Run as a private child in the target compiler directory, with no lab imports."""

from compiler01 import Parser
from syntax01 import Error
import sys
from time import perf_counter_ns


def run(source):
    try:
        p = Parser(source).parse()
    except Error as err:
        return err.code, err.pos, err.message, err.related
    return p.records, p.entities, p.functions


def elapsed(call, n):
    start = perf_counter_ns()
    for _ in range(n):
        call()
    return perf_counter_ns() - start


def main():
    with open("sample.nova", encoding="utf-8") as f:
        text = f.read()
    n = int(sys.argv[1])
    run(text)
    ns = elapsed(lambda: run(text), n)
    with open("/proc/self/status") as f:
        rss = next(line.split()[1] for line in f if line.startswith("VmHWM:"))
    from hashlib import sha256

    result = run(text)
    if isinstance(result[1], set):
        result = result[0], sorted(result[1]), result[2]
    digest = sha256(repr(result).encode()).hexdigest()
    del result
    raw = transfer = 0
    if Parser.__module__ == "tree_adapter":
        import tree_adapter

        native = tree_adapter._native
        parse = native.parse
        raw = elapsed(lambda: parse(text), n)
        saved = parse(text)
        try:
            native.parse = lambda _: saved
            transfer = elapsed(lambda: run(text), n)
        finally:
            native.parse = parse
    print(ns, rss, digest, raw, transfer)


if __name__ == "__main__":
    main()
