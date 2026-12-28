"""Use the D134 C algorithm verbatim except for addressing named row fields."""
from local_time import rt

native = rt.native
foreign = native.foreign


def source(task):
    flat = foreign.source(task, "c")
    fields = native.FIELDS[task]
    width = len(fields)
    assert width == foreign.width(task)
    assert all(fields[col] == name for name, col, _ in foreign.FIELDS[task])
    layout = [
        "typedef struct { int32_t " + ", ".join(fields) + "; } Entry;",
        f'_Static_assert(sizeof(Entry) == {4*width}, "size");',
        '_Static_assert(_Alignof(Entry) == _Alignof(int32_t), "alignment");',
        '_Static_assert(8 % _Alignof(Entry) == 0, "alignment after input guard");',
        *(f'_Static_assert(offsetof(Entry, {name}) == {4*i}, "offset");'
          for i, name in enumerate(fields)),
    ]
    assert flat.startswith(foreign.C_HEADER)
    code = foreign.C_HEADER + "\n".join(layout) + "\n\n" + flat[len(foreign.C_HEADER):]
    edits = [
        ("const int32_t *xs = (const int32_t *)words;", "const Entry *xs = (const Entry *)words;"),
        (f"const size_t i = j * {width};", "const size_t i = j;"),
        (f"const size_t i = --j * {width};", "const size_t i = --j;"),
    ]
    for old, new in edits:
        assert code.count(old) == 1
        code = code.replace(old, new)
    # Each subscript occurs in both loop bodies. The next record only
    # contributes its key. In T the current row contributes end.
    current = 0 if task == "S" else 1
    for i in range(current, width + 1):
        old = f"xs[i + {i}]" if i else "xs[i]"
        new = f"xs[i].{fields[i]}" if i < width else f"xs[i + 1].{fields[0]}"
        assert code.count(old) == 2
        code = code.replace(old, new)
    return code
