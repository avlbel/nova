"""One process per run. Bind old drivers to this corpus, keep their archived data intact."""
import argparse
from pathlib import Path

from common import ROOT, TASKS, SEEDS, checked_kit
import foreign
import native
import judge
import model
from drafts import correct
import recurrence

PROGRAMS = ROOT/"programs.json"
PILOT = ROOT/"reference.json"


def configure(pilot=False):
    recurrence.configure()
    native.ROOT = ROOT
    native.SEEDS = SEEDS
    native.expected = model.expected
    native.checked_kit = checked_kit
    judge.packet = model.packet
    if pilot:
        # Only the two relevant executables, never mix these times with the final series.
        native.NOVA = ("b4",)
        foreign.MODES = ("c",)
        native.SERIES = ("pilot-a", "pilot-b")


def results(pilot=False, verbose=False):
    configure(pilot)
    return native.results(PILOT if pilot else PROGRAMS, verbose=verbose)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--new", type=Path)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--programs", type=Path)
    args = parser.parse_args()
    if (not __debug__ or bool(args.kit) != bool(args.new or args.sanitize)
            or (args.sanitize and args.new) or (args.second and not args.kit)):
        parser.error("keep assertions, use --kit with either --new or --sanitize")
    if args.new and args.new.exists():
        parser.error("need a fresh directory")
    programs = args.programs or (PILOT if args.pilot else PROGRAMS)
    if args.pilot:
        import json
        assert json.loads(programs.read_text()) == {t:[correct(t)] for t in TASKS}
    configure(args.pilot)
    if args.kit:
        seed = SEEDS[args.second]
        native.collect(args.kit.resolve(), args.new, seed, args.sanitize, programs)
        if args.new:
            native.replay(args.new, seed, programs, verbose=True)
    else:
        native.results(programs, verbose=True)


if __name__ == "__main__":
    main()
