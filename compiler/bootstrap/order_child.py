"""Private compiler driver. Keep the original parsing and variable lookup."""

import json
import sys

import compiler01
from bind_child import outcome


class Scheduled(compiler01.Parser):
    def parse(self):
        super().parse()
        self.events = [(kind, self.items[at][0]) for kind, at in visits]
        return self


def run(text, ir):
    try:
        return outcome(text, ir)
    except RecursionError:
        return ["RecursionError"]


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        compiler01.Parser = Scheduled
    for row in sys.stdin:
        source, visits = json.loads(row)
        print(json.dumps([run(source, False), run(source, True)]), flush=True)
