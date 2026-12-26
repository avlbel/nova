"""Common CLI, table and execution checks for extensions to the value profile."""

from argparse import ArgumentParser
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
import resource
import tempfile
from types import ModuleType
from typing import Optional

import let_cli
import member_cli
import order_check
import result_examples
import snapshot_cli as cli
import snapshot_run
import result_cli
import value_cli
import value_examples


@dataclass(frozen=True)
class Study:
    control: ModuleType
    candidate: ModuleType
    marker: bytes
    patch: ModuleType
    fields: ModuleType
    examples: ModuleType
    counts: tuple
    stops: dict
    previous: Optional["Study"] = None

    def module(self):
        return self.patch.ordered(order_check.program())

    def install(self, root, keys, sanitize=False):
        return cli.install(root, keys, sanitize, control=self.control, candidate=self.candidate,
                           marker=self.marker)

    def inputs(self, smoke):
        yield from (self.previous or value_cli).inputs(smoke)
        yield from self.fields.directed()
        yield self.module()
        yield from self.examples.shapes(16)
        for _, text, _ in self.examples.programs():
            yield text
        if not smoke:
            yield from self.fields.matrix()

    def extra(self, compare, smoke):
        (self.previous or value_cli).extra(compare, smoke)
        for text in self.examples.shapes(16):
            for flags in (("--inspect", "--compact-json"), ("--emit-c", "--opt-ir")):
                assert compare(text, flags)[0] == "ok"
        for focus in ("first", "f"):
            result = compare("fn first(){missing()}\n" + next(self.examples.shapes(1)),
                             ("--inspect", "--partial", "--compact-json", "--focus", focus))
            assert result[0] == "E_UNKNOWN" and result[2]
        if not smoke:
            for text in self.fields.directed():
                compare(text)
                compare(text, ("--inspect", "--opt-ir", "--compact-json"))
            for option in ("--emit-c", "--inspect"):
                for flags in ((), ("--opt-ir",)):
                    assert compare(self.module(), (option, *flags))[0] == "ok"
            for text in self.examples.shapes(512):
                assert compare(text)[0] == "ok"

    def check(self, root, smoke, sanitize):
        keys = ("python", cli.OLD[0], cli.NEW[0]) if smoke else cli.KEYS
        envs = self.install(root, keys, sanitize)
        member_cli.controls(root, envs, builder=self.candidate)
        counts = member_cli.compare_tables(root, envs, self.inputs(smoke), self.fields.Reference)
        assert counts["sources"] == self.counts[0 if smoke else 1]
        cli.commands(root, envs, smoke, sanitize, base=result_cli.BASE, size=129,
                     extra=self.extra)

    def execute(self, root):
        stops = {**let_cli.TRAPS, "resultFirst": "7:13", "resultUnused": "7:17",
                 "resultWrite": "9:9", "valueFirst": "5:9", "valueDivisor": "6:9",
                 "valueUnused": "7:38"}
        programs = list(chain(let_cli.programs(), result_examples.programs(), value_examples.programs()))
        profiles, current = [], self
        while current:
            profiles.append(current)
            current = current.previous
        for profile in reversed(profiles):
            assert not stops.keys() & profile.stops.keys()
            stops.update(profile.stops)
            programs.extend(profile.examples.programs())
        snapshot_run.run(root, install=self.install, traps=stops, extra=programs)

    def main(self):
        if not __debug__:
            raise SystemExit("use Python without -O")
        opt = ArgumentParser(description=__doc__)
        mode = opt.add_mutually_exclusive_group()
        mode.add_argument("--smoke", action="store_true")
        mode.add_argument("--sanitize", action="store_true")
        mode.add_argument("--run", action="store_true")
        args = opt.parse_args()
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        with tempfile.TemporaryDirectory() as work:
            if args.run:
                self.execute(Path(work))
            else:
                self.check(Path(work), args.smoke, args.sanitize)
