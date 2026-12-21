"""Count guarded paths and preserve rejected modules and entire fallback bodies."""

from collections import Counter
import csv

from field_audit import modules, HERE, Error, optimize, digest
from projectpass import generate


def audit(emit=generate):
    count = Counter()
    with (HERE / "field_audit.csv").open() as f:
        for (name, text), row in zip(modules(), csv.DictReader(f), strict=True):
            count["modules"] += 1
            assert name == row["source"] and digest(text) == row["input"]
            try:
                base = optimize(text, compact=True)[0]
            except Error as original:
                try:
                    emit(text)
                except Error as other:
                    assert original.code == other.code == row["status"]
                    assert str(original) == str(other)
                else:
                    raise AssertionError(name)
                count["rejected"] += 1
                continue
            assert row["status"] == "ok" and digest(base.build(True)) == row["output"]
            comp, plans = emit(text)
            assert comp.info == base.info and comp.done.keys() == base.done.keys()
            assert bool(plans) == bool(row["reads"]), name
            assert len(plans) <= 1
            if not plans:
                assert comp.build(True) == base.build(True)
            for key, old in base.done.items():
                count["functions"] += 1
                if key not in plans:
                    assert old == comp.done[key]
                    continue
                header, original = old.split("\n", 1)
                new = comp.done[key]
                assert new.startswith(header + "\nif (") and new.endswith(original)
                plan = plans[key]
                count["suffix" if plan["suffix"] else "full"] += 1
                sites = row["reads"].split()
                for read, site in zip(plan["reads"], sites, strict=True):
                    lo, hi = read["interval"]
                    assert site.startswith(
                        f"{key}@{plan['store']}->{read['site']}.{read['field']}[{lo}..{hi}]?"
                    )
                    assert site.endswith(f"<{plan['limit']}.len")
                    count["reads"] += 1
    print(dict(count))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    audit()
