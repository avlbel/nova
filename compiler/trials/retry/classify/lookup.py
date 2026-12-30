"""An eight-predicate lookup for one immutable word in a private transition."""
from dataclasses import dataclass
import operator
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"profile"))
from prepare import passing
from passing import require, Skip, nodes

OPS = {"==": operator.eq, "!=": operator.ne, ">=": operator.ge,
       "<=": operator.le, ">": operator.gt, "<": operator.lt}


@dataclass
class Table:
    key: str
    bits: dict
    flags: bytes
    above: int


def predicate(x, param, depth=0):
    """Prove the predicate total and constant on all words > 255."""
    require(depth <= 3 and x.op == "binary")
    op, a, b = x.args
    if op in ("&&","||"):
        left = predicate(a,param,depth+1)
        right = predicate(b,param,depth+1)
        if op == "&&":
            return lambda word: left(word) and right(word)
        return lambda word: left(word) or right(word)
    require(op in OPS and a.op == "id" and a.args == (param,))
    require(b.op == "literal" and len(b.args) == 1)
    token = b.args[0]
    require(isinstance(token,str) and re.fullmatch(r"0|[1-9][0-9]{0,2}",token))
    bound = int(token)
    require(bound < 256)
    return lambda word: OPS[op](word,bound)


def discover(params,body):
    candidates = []
    items = list(nodes(body))
    for param,typ in list(params.items())[1:]:
        if typ != "usize":
            continue
        tests = [n.args[0] for n in items if n.op == "if" and any(
            x.op == "id" and x.args == (param,) for x in nodes([n.args[0]]))]
        if not tests:
            continue
        require(3 <= len(tests) <= 8)
        require(not any(n.op in ("var","let") and n.args[0]==param for n in items))
        require(not any(n.op=="assign" and n.args[0].op=="id" and
                        n.args[0].args==(param,) for n in items))
        require(not any(n.op=="unary" and n.args[0].startswith("&") for n in items))
        tests_by_id = {id(test):1 << i for i,test in enumerate(tests)}
        require(len(tests_by_id)==len(tests))
        predicates = [predicate(test,param) for test in tests]

        def mask(word):
            return sum(int(p(word)) << i for i,p in enumerate(predicates))

        candidates.append(Table(param,tests_by_id,bytes(map(mask,range(256))),mask(256)))
    require(len(candidates)==1)
    return candidates[0]


class Lookup(passing.Private):
    def __init__(self, c, key, table):
        super().__init__(c,key)
        self.table = table
        self.used = set()

    def definition(self, force):
        values = self.table.flags
        x = "v_"+self.table.key
        self.emit("static const unsigned char category[256] = {")
        for i in range(0,256,16):
            self.emit("    "+",".join(map(str,values[i:i+16]))+",")
        self.emit("};")
        self.emit(f"unsigned char flags = {x} < 256 ? category[{x}] : {self.table.above};")
        body = super().definition(force)
        require(self.used == set(self.table.bits))
        return body

    def eval(self, x, want=None):
        bit = self.table.bits.get(id(x))
        if bit is None:
            return super().eval(x,want)
        require(want=="bool" and id(x) not in self.used)
        self.used.add(id(x))
        return self.temp("bool",f"(flags & {bit}u) != 0")


def choose(c,code,owner,*,levels=0):
    """Alter only the private root. Unproven cases keep the original carry path."""
    carry,plan = passing.choose(c,code,owner,levels=levels)
    if not plan:
        return carry,{}
    key, = plan[owner]
    try:
        _,params,_,body = c.fns[key]
        table = discover(params,body)
    except (Skip,RecursionError):
        return carry,{}

    def factory(comp,name):
        return Lookup(comp,name,table) if name==key else passing.Private(comp,name)

    out,report = passing.choose(c,code,owner,private=factory,levels=levels)
    if not report:
        return carry,{}
    report[owner][key].update(param=table.key,bits=len(table.bits),above=table.above,
                              flags=table.flags.hex())
    return out,report
