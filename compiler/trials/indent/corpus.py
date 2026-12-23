"""Token accounting on the frozen Nova corpus, one message per file."""

from collections import Counter
import subprocess as sp
import tiktoken
from play import COMP, Parser
from tasks import BASE, layout


def source_files():
    names = (
        sp.check_output(["git", "ls-tree", "-r", "--name-only", BASE], cwd=COMP.parent)
        .decode()
        .splitlines()
    )
    return [
        sp.check_output(["git", "show", BASE + ":" + p], cwd=COMP.parent).decode()
        for p in names
        if p.endswith(".nova")
    ]


if __name__ == "__main__":
    docs = source_files()
    enc = tiktoken.get_encoding("o200k_base")

    def tokens(text):
        return [t for t, _ in Parser(text).items]

    ref = list(map(tokens, docs))
    print(len(docs), sum(len(s.splitlines()) for s in docs), sum(map(len, ref)))
    for style in ("four", "two", "one", "tab", "zero", "flat"):
        texts = [layout(s, style) for s in docs]
        assert list(map(tokens, texts)) == ref
        sizes = [len(enc.encode_ordinary(s)) for s in texts]
        if style == "four":
            assert texts == docs
            base = sizes
        print(
            style,
            sum(len(t.encode()) for t in texts),
            sum(sizes),
            Counter((a > b) - (a < b) for a, b in zip(sizes, base)),
        )
