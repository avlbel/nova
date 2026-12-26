"""Run inside one installation. Only Members.member sees the substitute table."""

import json
import runpy
import sys


class Fallback(Exception):
    pass


class Forbidden:
    def get(self, *args):
        raise Fallback


def check(text, ir, remove=False):
    events = []
    strict = False

    def observe(self, node, receiver, records):
        token = getattr(node, "member_token", None)
        target = self.links[token] if token is not None else 0
        event = [node.pos, token, receiver, node.args[1], target]
        events.append(event)
        if strict and remove and len(events) == 1:
            assert target
            self.links = list(self.links)
            self.links[token] = 0
        return member(self, node, receiver, forbidden if strict else records)

    Members.member = observe
    reply = outcome(text, ir)
    baseline, events = events, []
    strict = True
    try:
        actual = outcome(text, ir)
    except Fallback:
        assert baseline[:len(events)] == events
        assert remove or not events[-1][-1]
        blocked = events[-1]
    else:
        assert not remove and actual == reply and baseline == events
        blocked = None
    finally:
        Members.member = member
    if not remove:
        assert next((e for e in baseline if not e[-1]), None) == blocked
    return reply, baseline, blocked


if __name__ == "__main__":
    from member_values import Members

    member = Members.member
    forbidden = Forbidden()
    outcome = runpy.run_path(sys.argv[1])["outcome"]
    for row in sys.stdin:
        text, remove = json.loads(row)
        print(json.dumps([check(text, ir, remove) for ir in (False, True)]), flush=True)
