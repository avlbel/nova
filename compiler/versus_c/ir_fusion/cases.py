"""Equivalent formulations, related folds and adversarial mutations."""

from pathlib import Path

SOURCE = (Path(__file__).resolve().parents[1] / "propagate/work.nova").read_text()
READ = "weights[ids[j]]"
MAP = "encode(events[i])"


def change(source, old, new):
    assert source.count(old) == 1, old
    return source.replace(old, new)


def cases():
    loops = change(SOURCE, "i < events.len", "events.len > i").replace(
        "j < ids.len", "ids.len > j"
    )
    cached = change(loops, "var ids", "let n = events.len\n        var ids").replace(
        "events.len > i", "n > i"
    )
    reordered = change(
        SOURCE, "        var sum: usize = 0\n        var j: usize = 0\n", ""
    ).replace("var i:", "var j: usize = 0\n        var sum: usize = 0\n        var i:")
    yield "original", SOURCE
    yield "reversed", loops
    yield "cached", cached
    yield "unit_left", SOURCE.replace("i + 1", "1 + i").replace("j + 1", "1 + j")
    yield "reordered", reordered
    yield "inline", change(SOURCE, MAP, "(events[i] % 65) * 3 + 1")
    yield "nested_calls", change(SOURCE, MAP, "slot(channel(events[i])) + 1")
    yield (
        "producer_let",
        change(
            SOURCE,
            "ids.push(" + MAP + ")",
            "let sum = " + MAP + "\n            ids.push(sum)",
        ),
    )
    yield "commuted_sum", change(SOURCE, "sum + " + READ, READ + " + sum")
    yield (
        "nested_branch",
        change(SOURCE, "var ids", "if weights.len >= 194 {\n        var ids").replace(
            "return sum", "return sum\n        }"
        ),
    )
    yield "seed", change(SOURCE, "sum: usize = 0", "sum: usize = 7")
    yield "final_counters", change(SOURCE, "return sum", "return sum + i + j")
    yield "no_table", change(SOURCE, READ, "ids[j]")


def rejected():
    yield "extra_use", change(SOURCE, "return sum", "return sum + ids.len")
    yield (
        "borrow",
        change(SOURCE, "return sum", "let a = &ids\n        return sum + a.len"),
    )
    yield "offset", change(SOURCE, "ids[j]", "ids[j+1]")
    yield "stride", change(SOURCE, "i + 1", "i + 2")
    yield "early_stop", change(SOURCE, "i < events.len", "i < events.len && i < 10")
    yield "reset", change(SOURCE, "while j", "j = 1\n        while j")
    yield "first_counter_dependency", change(SOURCE, "sum + " + READ, "i + " + READ)
    yield "possible_trap", change(SOURCE, "code % 65", "64 / (code % 2)")
    yield (
        "divergence",
        change(
            SOURCE,
            "return code % 65",
            "while code > 3 { continue }\n    return code % 65",
        ).replace(READ, "ids[j]"),
    )
    yield "short_table", change(SOURCE, ">= 194", ">= 193")
    yield "mutable_table", change(SOURCE, "weights: &Array", "weights: &mut Array")
    yield "between", change(SOURCE, "var sum", "ids.truncate(0)\n        var sum")
    yield "nonzero_start", change(SOURCE, "i: usize = 0", "i: usize = 1")
    yield (
        "preexisting_elements",
        change(SOURCE, "var i:", "ids.push(1)\n        var i:"),
    )
