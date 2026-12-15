"""Sufficient condition for using id as the version of a local Store handle."""
from compact01 import nodes, writes, plan_store
from syntax01 import Parser


def prove(text):
    """Apply to validated code. Return the trusted event bound or None."""
    program = Parser(text).parse()
    _, params, ret, body = program.functions["run"]
    plan = plan_store(params, ret, body, program.records)
    if not plan or plan.layout != "Local":
        return None
    ast = list(nodes(body))
    loops = [x for x in ast if x.op in ("loop", "while")]
    if len(loops) != 1 or any(x.op == "continue" for x in ast):
        return None
    loop = loops[0]
    if loop.op != "while" or loop not in body:
        return None
    cond, rows, _ = loop.args
    if not rows or cond.op != "binary" or cond.args[0] != "<":
        return None
    _, counter, limit = cond.args
    if counter.op != "id" or limit.op != "id":
        return None
    i, n = counter.args[0], limit.args[0]
    if params.get(n) != "usize" or n in writes(body) or i in writes(rows[:-1]):
        return None
    # The counter is usize by comparison with n. Its starting value may be
    # nonzero. Strict increment, i<n and the entry guard n<=UINT32_MAX suffice.
    def successor(x):
        return (x.op == "binary" and x.args[0] == "+" and
                x.args[1].op == "id" and x.args[1].args == (i,) and
                x.args[2].op == "literal" and x.args[2].args == ("1",))

    last = rows[-1]
    if (last.op != "assign" or last.args[0].op != "id" or
            last.args[0].args != (i,) or not successor(last.args[1])):
        return None
    births = [x for x in ast if x.op == "call" and x.args[0].op == "field"
              and x.args[0].args[1] == "create"]
    if len(births) != 1 or not any(x is births[0] for x in nodes(rows[:-1])):
        return None
    record = births[0].args[1][0]
    if record.op != "record" or not successor(dict(record.args[1])["id"]):
        return None
    return n
