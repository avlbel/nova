"""Compare isolated CLI installations, the D128 generator and the checked C baseline."""

import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import select_cli as old
import digit_check as checks
from interval_check import extended
from interval_sum import emit, WINDOW

SEEDS = (2015301, 2015302)
CLOSE = (old.HERE / "close.nova").read_text()


class Commands(old.Commands):
    base = "cf057ec553135d6082e30e47a9270e35341f0047"
    new = "a2c24301066c76b676308ca36c9fb271373bd40e"
    cases = dict(
        direct=checks.DIRECT,
        close=CLOSE,
        mismatch=CLOSE.replace("% 2097152", "% 1024", 1),
        mutable=checks.DIRECT.replace("&Array", "&mut Array"),
        select=old.WIDE,
        store=old.CASES["store"],
        choose=old.CASES["choose"],
    )
    changed = ("direct", "close")
    feature = "digits"
    pairs = (("plain", "plain"), ("base", "plain"), ("plain", feature))

    def options(self, mode):
        return ["--ir-digits"] if mode == self.feature else []

    def expected(self, text):
        return emit(text, "window")[0].encode()

    def emit(self, text, variant):
        assert variant == "window"
        (rc, code, err), _ = self.invoke(text, self.feature)
        assert not rc and not err
        (rc, out, err), _ = self.invoke(text, self.feature, inspect=True)
        assert not rc and not err
        expected, trace = emit(text, variant)
        assert code == expected.encode()
        reports = {}
        for name, entry in json.loads(out).items():
            facts = entry["ir"]["digits"]
            original = trace[name]["digits"]
            assert facts.items() >= original.items()
            assert facts["applied"] == ("reason" not in original)
            if facts["applied"]:
                assert facts["window_pairs"] == WINDOW
                assert facts["pair_limit_exclusive"] == min(original["radices"])
                assert facts["fallback"] == "checked"
            reports[name] = {"digits": facts}
        return code.decode(), reports


def audit(cli):
    totals = Counter()
    for name, library, text in old.corpus(True, cli.new):
        applies = library and text in (checks.DIRECT, CLOSE)
        for inspect in (False, True):

            def get(mode, structured=True):
                return cli.invoke(text, mode, library, inspect, structured)[0]

            before = get("base")
            assert before == get("plain"), (name, library, inspect)
            rc, out, err = get(cli.feature)
            assert rc == before[0] and err == before[2], (name, library)
            if rc:
                raw = get("base", False)
                assert raw == get("plain", False) == get(cli.feature, False)
            if rc or not inspect:
                if applies:
                    assert not rc and out != before[1] and out == cli.expected(text)
                else:
                    assert out == before[1], (name, library)
            else:
                report = json.loads(out)
                for entry in report.values():
                    facts = entry["ir"].pop("digits")
                    assert facts["applied"] == applies, (name, facts)
                    if not applies:
                        assert facts["reason"]
                assert report == json.loads(before[1]), (name, library)
        totals["error" if rc else "changed" if applies else "same"] += 1
    print(dict(totals))
    assert sum(totals.values()) == 242 and totals["changed"] == 2


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--folder", type=Path)
    p.add_argument("--repeat", action="store_true")
    options = p.add_mutually_exclusive_group()
    options.add_argument("--new", type=Path)
    for opt in ("match", "corpus", "check", "sanitize"):
        options.add_argument("--" + opt, action="store_true")
    args = p.parse_args()
    archive = "digit_cli19_repeat" if args.repeat else "digit_cli19"
    folder = args.new or args.folder or old.HERE / archive
    seed = SEEDS[args.repeat]
    if args.new or args.match or args.corpus or args.check or args.sanitize:
        with TemporaryDirectory() as work:
            tmp = Path(work)
            cli = Commands(tmp)
            if args.corpus:
                return audit(cli)
            if args.check or args.sanitize:
                checks.audit(("window",), cli.emit)
                return checks.test(tmp, args.sanitize, ("window",), cli.emit, extended)
            old.collect(cli, folder, seed, args.match)
    old.report(folder, seed, Commands)


if __name__ == "__main__":
    main()
