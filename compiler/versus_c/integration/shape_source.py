"""Vary exactly the same three factors in the six calibration sources."""

from itertools import product

FORMS = tuple(product((1009, 1024), (False, True), (False, True)))
RAW = {
    "nova": ("3 * reading + 7", "reading"),
    "c": ("3*(xs[i]%1009)+7", "xs[i]%1009"),
    "rust": ("3 * (x % 1009) + 7", "x % 1009"),
    "go": ("3*(x%1009) + 7", "x%1009"),
    "goose": ("3 * (xs[i] % 1009) + 7", "xs[i] % 1009"),
}
MAXIMUM = {
    "nova": (
        ("var total:", "var high: usize = 0\n    var total:"),
        ("j = j + 1", "if values[j] > high { high = values[j] }\n        j = j + 1"),
        ("return total + alerts", "return total + alerts + high"),
    ),
    "c": (
        ("alerts=0;", "alerts=0, high=0;"),
        ("alerts+=k>", "if (k>high) high=k;\n        alerts+=k>"),
        ("total+alerts;", "total+alerts+high;"),
    ),
    "rust": (
        ("let mut total", "let mut high = 0;\n    let mut total"),
        ("total += k;", "high = high.max(k);\n        total += k;"),
        ("total + alerts;", "total + alerts + high;"),
    ),
    "go": (
        ("var total, alerts", "var high, total, alerts"),
        ("total += k", "if k > high { high = k }\n\t\ttotal += k"),
        ("total + alerts", "total + alerts + high"),
    ),
    "goose": (
        ("var alerts", "var high:u64 = 0;\n    var alerts"),
        ("total += k;", "if k > high { high = k; }\n        total += k;"),
        ("total + alerts;", "total + alerts + high;"),
    ),
}


def change(text, language, d, affine, high):
    if language in ("two", "cpp"):
        language = "c"
    if not affine:
        old, new = RAW[language]
        assert text.count(old) == (2 if language == "c" else 1)
        assert text.count("1700") == 1
        text = text.replace(old, new).replace("1700", "564")
    if high:
        for old, new in MAXIMUM[language]:
            assert text.count(old) == 1, (language, old)
            text = text.replace(old, new)
    assert "1009" in text
    return text.replace("1009", str(d))
