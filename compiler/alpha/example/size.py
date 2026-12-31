"""Visible answer alone compared with three hex lines. No model is invoked."""
import random
import tiktoken

from example import ROOT, expected


if __name__ == "__main__":
    codec = tiktoken.get_encoding("o200k_base")
    tokens = lambda data: len(codec.encode(data.decode()))
    for file in ("compare.nova", "../library/decimal.nova", "files.h", "example.py"):
        print(file, tokens((ROOT/file).read_bytes()))
    print("case hex_bytes hex_tokens answer_bytes answer_tokens")
    data = random.Random(31242).randbytes(65537)
    for name, triple in (("D", (b"A\n", b"A\n", b"\nA")),
                         ("T", (b"\nA", b"A\n", b"\nA")),
                         ("tie", (b"\n\n",)*3),
                         ("large", (data, data[:-1], data)),
                         ("neither", (data, data+b"\x00", data[1:]))):
        lines = "".join(x.hex()+"\n" for x in triple).encode()
        answer = expected(*triple)
        print(name, len(lines), tokens(lines), len(answer), tokens(answer))
