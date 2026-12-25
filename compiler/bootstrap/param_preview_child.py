"""Compare supplied or native field facts. Only tests mutate the table."""

from hashlib import sha256
import json
import sys

from compiler01 import Compiler, Error
from tree_adapter import Parser


NATIVE = False


def compile_one(text, headers, pairs, mode):
    used = set()
    try:
        p = Parser(text).parse()
        b = p.bindings
        expected = dict(pairs)
        if NATIVE:
            for site, target in pairs:
                assert b.links[site] == target, (site, b.links[site], target)
                assert target in b.members
            if mode == "missing":
                del b.members[pairs[0][1]]
        else:
            b.links = list(b.links)
            if mode != "missing":
                for name, fields in headers:
                    b.register(name, p.records[name], fields, 0, len(fields))
            for site, target in pairs:
                assert not b.links[site] and b.items[site][0] == b.items[target - 1][0]
                b.links[site] = target
        if mode == "clear":
            b.links = list(b.links)
            for site, _ in pairs:
                b.links[site] = 0
        if mode == "swap":
            b.links = list(b.links)
            a, z = pairs[:2]
            b.links[a[0]] = z[1]
        if mode == "type":
            target = pairs[0][1]
            owner, name, typ = b.members[target]
            assert typ == "bool"
            b.members[target] = owner, name, "i32"
        member = b.member

        def observe(node, receiver, records):
            value = member(node, receiver, records)
            site = getattr(node, "member_token", None)
            if site in expected and mode not in ("type", "clear"):
                assert value == records[receiver][node.args[1]]
                used.add(site)
            return value

        b.member = observe
        comp = Compiler(text, _parsed=p)
        result = json.dumps([comp.build(True), comp.info], sort_keys=True).encode()
        reply = ["ok", sha256(result).hexdigest()]
    except Error as err:
        reply = [err.code, err.pos, err.message, err.related]
    except RuntimeError as err:
        if mode == "normal" or str(err) != "inconsistent snapshot field":
            raise
        reply = ["inconsistent"]
    return reply, sorted(used)


if __name__ == "__main__":
    NATIVE = sys.argv[1:] == ["native"]
    for line in sys.stdin:
        text, headers, pairs, control = json.loads(line)
        if control == "pair":
            for mode in ("missing", "swap"):
                assert compile_one(text, headers, pairs, mode)[0] == ["inconsistent"]
            assert compile_one(text, headers, pairs, "type")[0][0] == "E_TYPE"
        reply = compile_one(text, headers, pairs, "normal")
        if control == "pair" and NATIVE:
            assert compile_one(text, headers, pairs, "clear")[0] == reply[0]
        if control == "earlier":
            assert compile_one(text, headers, pairs, "missing") == reply
        print(json.dumps(reply))
