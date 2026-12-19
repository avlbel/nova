"""Build the common source prices and aided menus without consulting the oracle."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.review.prepare import reports
from trials.window.play import BUDGET, HERE, TASKS, aid, digest, snippet


def menu(items, tokens):
    prices = {k: tokens(snippet(k)) for k in TASKS}
    costs = {mode: [tokens(aid(mode, block, items)) for block in range(3)]
             for mode in ("read", "short", "full", "all")}
    assert all(max(v) <= BUDGET for k, v in costs.items() if k != "all")
    return dict(digest=digest(), prices=prices, aid_tokens=costs)


def main():
    import tiktoken
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", type=Path)
    args = parser.parse_args()
    enc = tiktoken.get_encoding("o200k_base")
    observed = reports(TASKS)
    result = menu(json.loads(observed), lambda s: len(enc.encode(s)))
    if args.write:
        args.write.mkdir()
        (args.write/"reports.json").write_text(observed)
        (args.write/"menu.json").write_text(json.dumps(result, indent=2)+"\n")
    else:
        assert json.loads((HERE/"menu.json").read_text()) == result
        assert (HERE/"reports.json").read_text() == observed
    print(result)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("assertions required")
    main()
