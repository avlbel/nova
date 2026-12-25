"""Inputs isolating the point at which a direct field fact becomes usable."""

from snapshot_ref import example


def controls():
    return [
        example("if let x=a[h] && let y=b[q]{return ((x)).cost+y.cost}"),
        example("if let x=a[q]{return x.cost}"),
        example("let s=make(3)\nlet t=s\nif let x=s[h]{return x.cost}"),
        example("let x=h\nif let x=a[q]{return x.cost}"),
        example("ghost()\nif let x=a[h]{return x.cost}"),
    ]
