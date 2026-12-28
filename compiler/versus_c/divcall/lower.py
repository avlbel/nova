"""Experimental ordinary Nova 0.1 libraries. Opt in from this directory only."""
from dataclasses import dataclass
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if not __package__:
    sys.path.insert(0,str(HERE.parents[1]))
from compiler01 import Compiler, Function, Error, ctype, nodes

MODES = ("base","clone","scale","d78")
SCALARS = {"usize", "&Array<usize>", "&mut Array<usize>"}
WIDE = "#if SIZE_MAX == UINT64_MAX && defined(__SIZEOF_INT128__) && defined(__GNUC__)"
D78 = """
#if SIZE_MAX == UINT64_MAX && defined(__SIZEOF_INT128__) && defined(__GNUC__)
#define FLOW_WIDE 1
typedef uint64_t FlowScale;
static inline FlowScale flow_prepare(uint64_t d) { return UINT64_MAX/d; }
static inline uint64_t flow_mod(uint64_t x, uint64_t d, FlowScale scale) {
    uint64_t q = (uint64_t)(((__uint128_t)x*scale)>>64);
    uint64_t r = x-q*d;
    return r>=d ? r-d : r;
}
#endif
"""


@dataclass(frozen=True)
class Site:
    node: object
    index: int
    dst: str
    args: tuple

    def assign(self, expression):
        return f"size_t {self.dst} = {expression};"


class Capture(Function):
    track_statements = True

    def __init__(self,*args):
        super().__init__(*args)
        self.next_site = None
        self.calls, self.mods = {}, {}

    def mark(self, group, x, args):
        # Both hooks are followed directly by materializing this usize result.
        assert self.next_site is None
        self.next_site = group,x,args

    def direct_call(self,x,name,actual):
        if self.comp.fns[name][2]=="usize":
            self.mark(self.calls,x,actual)
        return super().direct_call(x,name,actual)

    def checked_remainder(self,x,a,b,lhs,rhs):
        self.mark(self.mods,x,(a,b))
        return super().checked_remainder(x,a,b,lhs,rhs)

    def nonzero_division(self,x,a,b,lhs,rhs):
        if x.args[0]=="%":
            self.mark(self.mods,x,(a,b))
        return super().nonzero_division(x,a,b,lhs,rhs)

    def temp(self,t,c,roots=frozenset(),path=()):
        pos = len(self.lines)
        v = super().temp(t,c,roots,path)
        if self.next_site:
            group,x,args = self.next_site
            self.next_site = None
            site = Site(x,pos,v.c,args)
            assert t=="usize" and self.lines[pos:]==[site.assign(c)]
            group[id(x)] = site
        return v


def identifier(node):
    return node.args[0] if node.op=="id" else None


def leaf(f, body):
    """Parameter slot, and the exact operand sites inside one checked helper."""
    if (f.result!="usize" or not set(f.params.values())<=SCALARS
            or not set(f.local_types)<={"usize","bool"}
            or any(n.op in ("call","init","loop","while") for n in nodes(body))):
        return None
    names = {identifier(site.node.args[2]) for site in f.mods.values()}
    if len(names)!=1:
        return None
    name = names.pop()
    if f.params.get(name)!="usize":
        return None
    return list(f.params).index(name),tuple(f.mods.values())


def signature(params):
    return ", ".join(ctype(t)+" v_"+name for name,t in params.items()) or "void"


class Prepared(Compiler):
    def __init__(self,text,mode,**kw):
        super().__init__(text,**kw)
        self.mode = mode
        self.ready = []
        self.leaves = {}
        self.decisions = {}
        self.copies = 0

    def checked_function(self,k,params,ret,body):
        f = Capture(self,k,params,ret)
        if not f.block(body,set()) and ret!="void":
            raise Error(self.fns[k][0],"missing return")
        assert f.next_site is None
        return f

    def declarations(self,peak=None):
        code = super().declarations(peak)
        if self.copies and self.mode!="clone":
            header = D78 if self.mode=="d78" else (HERE.parent/"divflow/scale.h").read_text()
            marker = WIDE+"\n#define FLOW_WIDE 1\n"
            if header.count(marker)!=1:
                raise ValueError("review the wide arithmetic header")
            code += header.replace(marker,WIDE+"\n")
        return code

    def plan(self,k,body,f):
        if (f.result!="usize" or not set(f.params.values())<=SCALARS
                or self._store_plan(k) is not None):
            return "profile",None
        loops = [n for n in nodes(body) if n.op in ("while","loop")]
        if len(loops)!=1 or loops[0].op!="while" or not any(s is loops[0] for s in body):
            return "loop",None
        loop = loops[0]
        bindings = {}
        for s in body:
            if s is loop:
                break
            if s.op=="let":
                name,t,r = s.args
                bounds = f.intervals.get(id(r))
                if t in (None,"usize") and bounds and 0<bounds[0]<bounds[1]:
                    bindings[name] = bounds
        if not bindings:
            return "divisor",None
        names,sites = set(),[]
        count = 0
        for n in nodes(loop.args[1]):
            if id(n) not in f.calls:
                continue
            helper = identifier(n.args[0])
            entry = self.leaves.get(helper)
            if not entry:
                continue
            slot,ops,_ = entry
            name = identifier(n.args[1][slot])
            if name not in bindings:
                return "argument",None
            names.add(name)
            sites.append((helper,f.calls[id(n)]))
            count += len(ops)
        if len(names)!=1 or count<2:
            return "shared_divisor",None
        name = names.pop()
        return "applied",(loop,name,bindings[name],sites,count)

    def finish_function(self,k,params,ret,body,f):
        super().finish_function(k,params,ret,body,f)
        self.ready.append((k,params,ret,body,f))

    def check_module(self,library):
        try:
            super().check_module(library)
            for args in self.ready:
                self.specialize(*args)
        finally:
            self.ready.clear()
            self.leaves.clear()

    def specialize(self,k,params,ret,body,f):
        eligible = leaf(f,body)
        if eligible and self._store_plan(k) is None:
            self.leaves[k] = (*eligible,f)
        reason,plan = self.plan(k,body,f)
        self.decisions[k] = dict(applied=False,reason=reason)
        if not plan:
            return
        loop,name,bounds,sites,count = plan
        self.copies += 1
        scaled = self.mode!="clone"
        lines = list(f.lines)
        start = f.statement_lines[id(loop)][0]
        if scaled:
            lines[start] = f"FlowScale nv_factor = flow_prepare(v_{name});\n"+lines[start]
        private = {}
        for callee,site in sites:
            symbol = f"nv_flow_{self.copies}_{callee}"
            if callee not in private:
                _,ops,g = self.leaves[callee]
                inner = list(g.lines)
                args = signature(g.params)
                if scaled:
                    args += ", FlowScale nv_factor"
                    for op in ops:
                        a,b = op.args
                        inner[op.index] = op.assign(f"flow_mod({a},{b},nv_factor)")
                private[callee] = (f"static inline size_t {symbol}({args}) {{\n"
                                   +"\n".join(inner)+"\n}\n")
            args = site.args+(("nv_factor",) if scaled else ())
            lines[site.index] = site.assign(symbol+"("+",".join(args)+")")
        public = f"size_t fn_{k}({signature(params)}) {{\n"+"\n".join(lines)+"\n}\n"
        fast = "".join(private.values())+public
        self.done[k] = WIDE+"\n"+fast+"#else\n"+self.done[k]+"#endif\n" if scaled else fast
        self.decisions[k] = dict(applied=True,reason=reason,parameter=name,interval=list(bounds),
                                 sites=count,helpers=list(private),calls=[s.node.pos for _,s in sites])


def lower(source,mode="scale"):
    if mode not in MODES:
        raise ValueError(mode)
    if mode=="base":
        c = Compiler(source,compact=True)
        return c.build(True), {k:dict(applied=False,reason="base") for k in c.fns}
    c = Prepared(source,mode,compact=True)
    return c.build(True), c.decisions


def main():
    import argparse
    import json
    parser = argparse.ArgumentParser(description="Experimental library emission only")
    parser.add_argument("source",type=Path)
    parser.add_argument("--mode",choices=MODES,required=True)
    parser.add_argument("--report",action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    try:
        code,report = lower(args.source.read_text(encoding="utf-8"),args.mode)
    except Error as exc:
        print(exc,file=sys.stderr)
        return 2
    print(json.dumps(report,ensure_ascii=False,sort_keys=True) if args.report else code,
          end="\n" if args.report else "")
    return 0


if __name__=="__main__":
    sys.exit(main())
