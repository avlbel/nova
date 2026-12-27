"""Opt-in structured analysis IR. No rewriting before ordinary validation."""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field

from diagnostics01 import conjuncts, is_conjunction
from intervals01 import FULL, bounds, intersect, ranged, scalar
from compiler01 import Compiler, Error, Function, borrowed, inner, owner, unique
from propagate01 import ARRAY, Inference, Output, Plan, join
from syntax01 import Node


class TypedFunction(Function):
    def eval(self, x, want=None):
        value = super().eval(x, want)
        self.types[id(x)] = value.t
        if borrowed(value.t):
            self.origins[id(x)] = value.roots
        return value

    def place(self, x):
        value = super().place(x)
        self.types[id(x)] = value.t
        return value


class Frontend(Compiler):
    function_class = TypedFunction

    def checked_function(self, k, params, ret, body):
        f = self.function_class(self, k, params, ret)
        f.types, f.origins = {}, {}
        if not f.block(body, set()) and ret != "void":
            raise Error(self.fns[k][0], "missing return")
        self.typed[k], self.functions[k] = f.intervals, f
        return f


@dataclass
class Op:
    id: int
    site: str
    op: str
    type: str
    scope: int
    tag: str = ""
    inputs: tuple = ()
    regions: list = field(default_factory=list)
    fields: tuple = ()
    root: int | None = None
    interval: tuple | None = None
    origins: tuple = ()
    reads: tuple = ()
    writes: tuple = ()
    risks: tuple = ()
    may_diverge: bool = False
    proof: str = ""
    guard: int | None = None
    less_than_len: tuple | None = None
    total_call: bool = False


class IR:
    """IDs are local to a function. Scope 0 is the function body.
    Inputs are ordered as evaluated. Mutable reads refer to a binding,
    not to its initializer. '*' means possible effects through aliases.
    """

    def __init__(self, inference, name):
        self.f = inference.base.functions[name]
        self.effects = inference.summaries
        self.facts = inference.plans[name]
        self.indices = set(self.f.index_sites.values())
        self.contracts = set(self.f.contract_sites.values())
        self.arithmetic = set(self.f.arithmetic_sites.values())
        site, params, self.result, body = inference.base.fns[name]
        self.ops, self.sites, self.regions = [], {}, []
        self.uses = defaultdict(list)
        self.pipeline, self.flow = None, None
        env = {}
        for k, t in params.items():
            p = self.add(site, "param", t, 0, k)
            p.root = env[k] = p.id
            if borrowed(t):
                p.origins = (p.id,)
            if ranged(t):
                p.risks = ("contract",)
        self.block(body, env)
        self.lifetimes = {
            v.id: {"scope": v.scope, "owner": owner(v.type), "borrowed_from": v.origins}
            for v in self.ops
            if v.op in ("let", "var", "param")
        }

    def add(self, site, kind, typ, scope, tag="", inputs=()):
        op = Op(len(self.ops), site, kind, typ, scope, tag, inputs)
        if scalar(typ) == "usize":
            op.interval = bounds(typ)
        self.ops.append(op)
        return op

    def block(self, body, env):
        scope = len(self.regions)
        rows = []
        self.regions.append(rows)
        for row in body:
            rows.append(self.lower(row, env, scope).id)
        return scope

    def lower(self, x, env, scope, joined=None):
        if joined is None and is_conjunction(x):
            operands = []
            for part in conjuncts(x, joins=True):
                if is_conjunction(part):
                    right, left = operands.pop(), operands.pop()
                    operands.append(self.lower(part, env, scope, (left, right)))
                else:
                    operands.append(self.lower(part, env, scope))
            result, = operands
            return result
        kind, a = x.op, x.args
        typ = self.f.types.get(id(x), "void")
        tag, parts = "", a
        control = kind in ("if", "while", "loop")
        if control:
            parts, env = a[:1], env.copy()
        elif kind == "assign":
            # The frontend evaluates the RHS before computing the place.
            parts = a[::-1]
        elif kind == "call":
            head, args = a
            if head.op == "id":
                tag, parts = head.args[0], args
            else:
                kind, tag, parts = "method", head.args[1], (head.args[0], *args)
        elif kind == "record":
            tag, parts = a[0], [v for _, v in a[1]]
        elif kind in ("binary", "unary", "literal", "id", "let", "var", "bind", "init"):
            tag = a[0]
        elif kind == "field":
            tag = a[1]
        elif kind == "string":
            tag = a[0].decode()
        args = joined
        if args is None:
            args = [self.lower(z, env, scope) for z in parts if isinstance(z, Node)]
        if kind in ("let", "var"):
            typ = a[1] or args[0].type
        elif kind == "init":
            typ = tag
        elif kind == "bind" or (kind == "binary" and tag == "&&"):
            typ = "bool"
        elif kind == "literal" and typ == "void":
            typ = "i32"  # magnitude in -2147483648
        elif kind == "index" and typ == "void":
            typ = inner(args[0].type)  # store lookup in a conditional binding
        v = self.add(x.pos, kind, typ, scope, tag, tuple(z.id for z in args))
        if kind == "record":
            v.fields = tuple(key for key, _ in a[1])
            # Field conversion follows the expression's own checks. Its
            # narrowed success interval cannot prove that conversion total.
            if any(id(expr) in self.contracts for _, expr in a[1]):
                v.risks = ("contract",)
        self.sites[v.id] = id(x)
        v.interval = self.facts.values.get(id(x), v.interval)
        v.origins = tuple(
            sorted(env[k] for k in self.f.origins.get(id(x), ()) if k in env)
        )
        if kind in ("let", "var", "bind"):
            env[tag] = v.root = v.id
            v.writes = (v.id,)
            if borrowed(typ):
                v.origins = args[0].origins
            if kind == "let" and v.interval and args[0].interval:
                v.interval = intersect(v.interval, args[0].interval)
            if ranged(typ):
                v.risks = ("contract",)
        elif kind == "id":
            v.root = env[tag]
            self.uses[v.root].append(v.id)
            v.reads = (v.root,)
        elif kind in ("index", "field", "method", "unary"):
            v.root = args[0].root
            v.reads = (v.root,) if v.root is not None else ("*",)
            if kind == "index" and id(x) in self.indices:
                v.risks = ("index",)
            elif kind == "method":
                v.risks = ("runtime",)
                if tag not in (
                    "has",
                    "get",
                    "find",
                    "read",
                    "byte",
                    "slice",
                    "slice_bytes",
                ):
                    v.writes = self.target(v.root)
            elif kind == "unary" and tag == "-":
                v.risks = ("overflow",)
        elif kind == "assign":
            v.root = args[1].root
            v.writes = self.target(v.root)
            if ranged(args[1].type) or args[1].type == "String":
                v.risks = ("store",)
        elif kind == "binary" and tag in ("+", "-", "*", "/", "%"):
            if tag in ("/", "%"):
                if typ != "usize" or not args[1].interval or args[1].interval[0] == 0:
                    v.risks = ("division",)
            elif typ != "usize" or id(x) in self.arithmetic:
                v.risks = ("overflow",)
        elif kind == "call":
            e = self.effects[tag]
            v.reads = ("*",) if e["reads"] else ()
            v.writes = ("*",) if e["writes"] else ()
            v.total_call = self.facts.calls.get(id(x), {}).get("total", False)
            if not v.total_call:
                v.risks = ("callee",) if e["may_trap"] else ()
                v.may_diverge = e["may_diverge"]
        elif kind == "init":
            v.risks = ("capacity",)
        elif kind == "return" and ranged(self.result):
            v.risks = ("contract",)
        if control:
            v.may_diverge = kind != "if"
            v.regions = [self.block(a[1], env.copy())]
            if kind == "if":
                v.regions.append(self.block(a[2], env.copy()))
        return v

    def target(self, root):
        if root is None or unique(self.ops[root].type):
            return ("*",)
        return (root,)

    def inputs(self, v):
        return [self.ops[i] for i in v.inputs]

    def dump(self):
        return {
            "flow": self.flow,
            "lifetimes": self.lifetimes,
            "regions": self.regions,
            "ops": [asdict(v) for v in self.ops],
        }


def storage(ir):
    """One lane element type per function. Prove an inductive invariant:
    each write introduces a bounded value or copies an existing element.
    """
    if ir.result == ARRAY:
        return None
    owners = set()
    used = set()
    opened = set()
    for v in ir.ops:
        if v.type == ARRAY:
            if v.op == "init":
                opened.add(v.id)
            elif v.op in ("let", "var") and ir.ops[v.inputs[0]].op == "init":
                owners.add(v.id)
                used.add(v.inputs[0])
            elif v.op != "id":
                return None
    if not owners or used != opened:
        return None
    if any(owners.intersection(v.origins) for v in ir.ops):
        return None
    stores = []
    for v in ir.ops:
        args = ir.inputs(v)
        for i, arg in enumerate(args):
            if arg.op != "id" or arg.root not in owners:
                continue
            if i or not (
                v.op == "index"
                or v.op == "field"
                and v.tag == "len"
                or v.op == "method"
                and v.tag in ("push", "truncate", "remove")
            ):
                return None
        if v.root not in owners:
            continue
        if v.op == "unary" and v.tag.startswith("&"):
            return None
        if v.op == "assign":
            stores.append(args[0])
        if v.op == "method" and v.tag == "push":
            stores.append(args[1])
    seeds = []
    for v in stores:
        while v.op == "id" and ir.ops[v.root].op == "let":
            v = ir.ops[ir.ops[v.root].inputs[0]]
        if v.op != "index" or v.root not in owners:
            seeds.append(v.interval or FULL)
    invariant = join(seeds)
    for v in ir.ops:
        if v.op == "index" and v.root in owners:
            v.interval = intersect(v.interval or FULL, invariant)
    return sorted(owners), invariant


def checks(ir, plan, normalize):
    """Facts hold along true edges. Invalidate on writes, including back edges."""

    def changes(v):
        # Summarize only the requested subtree. Retaining a set of every
        # prefix's writes would require quadratic space on wide conditions.
        roots = set()
        pending = [v]
        while pending:
            item = pending.pop()
            roots.update(item.writes)
            pending.extend(ir.inputs(item))
            for region in item.regions:
                pending.extend(ir.ops[i] for i in ir.regions[region])
        return roots

    def kill(facts, roots):
        if "*" in roots:
            return {}
        return {
            key: proof for key, proof in facts.items() if not roots.intersection(key)
        }

    # A true conjunction adds facts in order. Each later term may
    # invalidate earlier facts before introducing its own. Reuse the
    # immediate prefix already queried at the preceding short circuit.
    prefixes = {}

    def guard(test):
        if not (normalize and test.op == "binary" and test.tag == "&&"):
            return simple_guard(test)
        pending = [test]
        facts = {}
        while pending:
            item = pending.pop()
            if item.id in prefixes:
                extra = prefixes.pop(item.id)
            elif item.op == "binary" and item.tag == "&&":
                left, right = ir.inputs(item)
                pending.extend((right, left))
                continue
            else:
                extra = simple_guard(item)
            if facts:
                facts = kill(facts, changes(item))
            facts.update(extra)
        prefixes[test.id] = facts
        return facts

    def simple_guard(test):
        if test.op != "binary":
            return {}
        l, r = ir.inputs(test)
        if test.tag == "<" or normalize and test.tag == ">":
            index, upper = (l, r) if test.tag == "<" else (r, l)
            if index.op == "id" and scalar(index.type) == scalar(upper.type) == "usize":
                writes = changes(upper)
                if "*" in writes or index.root in writes:
                    return {}
                facts = {(index.root,): test.id}
                # A snapshot of len remains current only for an immutable
                # input. A local owner can shrink after taking the snapshot.
                snapshot = False
                while normalize and upper.op == "id" and ir.ops[upper.root].op == "let":
                    upper = ir.ops[ir.ops[upper.root].inputs[0]]
                    snapshot = True
                if (
                    upper.op == "field"
                    and upper.tag == "len"
                    and ir.ops[upper.inputs[0]].op == "id"
                ):
                    bound = ir.ops[upper.root]
                    if not snapshot or (
                        bound.op == "param" and bound.type.startswith("&Array<")
                    ):
                        test.less_than_len = (index.root, upper.root)
                        facts[test.less_than_len] = test.id
                return facts
        if (
            test.tag in (">=", ">", "==")
            and l.op == "field"
            and l.tag == "len"
            and ir.ops[l.inputs[0]].op == "id"
            and r.op == "literal"
        ):
            return {(None, l.root): (int(r.tag) + (test.tag == ">"), test.id)}
        return {}

    def logical(root, facts):
        # The right side sees facts from the true edge of the left side.
        # On exit, only the saved facts minus possible writes survive.
        pending = [("visit", root, None)]
        while pending:
            action, item, saved = pending.pop()
            if action == "right":
                left, right = ir.inputs(item)
                if normalize:
                    pending.append(("leave", right, facts))
                    facts = facts | guard(left)
                pending.append(("visit", right, None))
            elif action == "leave":
                facts = kill(saved, changes(item)) if saved else {}
            elif item.op == "binary" and item.tag == "&&":
                pending.append(("right", item, None))
                pending.append(("visit", ir.ops[item.inputs[0]], None))
            else:
                facts = visit(item, facts)
        return facts

    def visit(v, facts):
        changed = changes(v) if v.regions else set(v.writes)
        if v.op in ("while", "loop"):
            facts = kill(facts, changed)
        args = ir.inputs(v)
        if v.op == "binary" and v.tag == "&&":
            return logical(v, facts)
        for x in args:
            facts = visit(x, facts)
        if v.regions:
            yes = guard(args[0]) if args else {}
            for n, region in enumerate(v.regions):
                block(region, facts if n else facts | yes)
        site = ir.sites[v.id]
        proof, witness = "", None
        if v.op == "index" and v.risks and args[0].op == "id":
            index = args[1]
            limit, source = facts.get((None, v.root), (0, None))
            if index.op == "id" and (index.root, v.root) in facts:
                proof, witness = "guard", facts[index.root, v.root]
            elif index.interval and index.interval[1] < limit:
                proof, witness = "range + guard", source
            if proof:
                plan.indices.add(site)
        if v.op == "binary" and v.tag in ("+", "-", "*") and v.type == "usize":
            l, r = args
            if site in ir.facts.safe:
                proof = "range"
            elif v.tag == "+":
                pairs = [(l, r), (r, l)] if normalize else [(l, r)]
                for index, step in pairs:
                    if (
                        index.op == "id"
                        and (index.root,) in facts
                        and step.interval
                        and step.interval[1] <= 1
                    ):
                        proof, witness = "guard", facts[index.root,]
                        break
            if proof:
                plan.safe.add(site)
        if proof and v.risks:
            v.risks = ()
            v.proof, v.guard = proof, witness
        return kill(facts, changed)

    def block(region, facts):
        for i in ir.regions[region]:
            facts = visit(ir.ops[i], facts)

    block(0, {})


class GraphFunction(TypedFunction):
    def emit(self, s):
        # Source-site maps still use instruction positions. No C body is kept.
        self.lines.append(None)


class GraphFrontend(Frontend):
    function_class = GraphFunction

    def finish_function(self, k, params, ret, body, f):
        self.done[k] = None  # preserve dependency order for effect inference


def _graphs(front, budget):
    inference = Inference(front, budget)
    for name in front.done:
        facts = inference.analyze(name, {}, Plan())
        inference.plans[name] = facts
        yield name, IR(inference, name), Plan(result=facts.result, calls=facts.calls)


def _analyze_local(ir, plan, pack, normalize):
    local = storage(ir)
    if local:
        plan.array, plan.elements = local
        if pack:
            plan.width = next(
                (w for w in (8, 16, 32) if plan.elements[1] < 2**w), None
            )
    checks(ir, plan, normalize)


def checked_graphs(source, *, library=False):
    """Checked structured IR for direct backends, without the C output pass."""
    front = GraphFrontend(source, compact=True)
    front.typed, front.functions = {}, {}
    front.check_module(library)
    graphs = {}
    for name, ir, plan in _graphs(front, 128):
        graphs[name] = ir
        if front._store_plan(name) is None:
            _analyze_local(ir, plan, pack=False, normalize=True)
    return graphs


def optimize(
    source,
    *,
    pack=True,
    eliminate=True,
    normalize=True,
    budget=128,
    fuse_lookup=False,
    stream=False,
    project=False,
    select=False,
    digits=False,
    split_frame=False,
    prove_count=False,
    prove_sum=False,
    reserve=None,
    compact=False,
    library=True,
    _output=None,
):
    """The historical IR API opts out of Store unless explicitly requested."""
    backend = Output
    if _output is not None:
        # Internal experiments share the local analysis and the checked program.
        if (not all((pack, eliminate, normalize, compact, library))
                or fuse_lookup or stream or project or select or digits or split_frame
                or prove_count or prove_sum or reserve is not None):
            raise ValueError("custom output requires local library mode")
        backend = _output
    if digits:
        if (not eliminate or fuse_lookup or stream or project or select or split_frame
                or reserve is not None or prove_count or prove_sum):
            raise ValueError("digit sums require elimination and a separate mode")
        from digits01 import DigitOutput

        backend = DigitOutput
    if select:
        if not eliminate or fuse_lookup or stream or project or split_frame or reserve is not None:
            raise ValueError("selection requires elimination and a separate fusion mode")
        from selection01 import SelectionOutput

        backend = SelectionOutput
    if project:
        if not eliminate or fuse_lookup or stream or split_frame or reserve is not None:
            raise ValueError("projection requires elimination and a separate fusion mode")
        from projection01 import ProjectionOutput

        backend = ProjectionOutput
    if split_frame:
        if not stream or not eliminate or fuse_lookup:
            raise ValueError("frame splitting requires stream fusion and elimination")
        from frame01 import SplitOutput

        backend = SplitOutput
    if (prove_count or prove_sum) and (not eliminate or fuse_lookup):
        raise ValueError("count and sum proofs require elimination and exclude lookup fusion")
    if reserve is not None and (
        reserve not in ("plain", "view") or not eliminate or fuse_lookup or stream
    ):
        raise ValueError("reservation requires plain or view, elimination and separate loops")
    if prove_sum or reserve:
        from reduction01 import Reduction
    front = Frontend(source, compact=False)
    front.typed, front.functions = {}, {}
    front.build(library=library)
    final = backend(source, compact=compact, _parsed=front.program)
    final.narrow, final.trace, final.plans = Counter(), {}, {}
    graphs = {}
    if project or select or digits:
        final.graphs = graphs
    if select:
        final.select_count = prove_count
    final.eliminate, final.lookup = eliminate, {}
    deferred = set()
    count_sites = defaultdict(list)
    for name, ir, plan in _graphs(front, budget):
        graphs[name] = ir
        final.plans[name] = plan
        if prove_sum or reserve:
            plan.reduction = Reduction(prove_sum, reserve)
        # A compact Store can replace the whole function and keep its
        # original body as a fallback. Preserve both bodies as a unit.
        # The graph and call facts still participate in module analysis.
        if final._store_plan(name) is not None:
            deferred.add(name)
            continue
        if fuse_lookup or stream:
            final.lookup[name] = ir
        _analyze_local(ir, plan, pack, normalize)
        if (stream or prove_count or plan.reduction) and eliminate:
            from flow01 import conditional_counts, plan as stream_plan

            pair = stream_plan(ir)
            if stream:
                ir.pipeline = pair
            if prove_count:
                for add, test in conditional_counts(ir, pair):
                    plan.safe.add(ir.sites[add.id])
                    add.risks = ()
                    add.proof, add.guard = "conditional count", test.id
                    count_sites[name].append(add.site)
            if plan.reduction:
                plan.reduction.analyze(ir, pair, plan)
    if _output is not None:
        final.prepare(graphs)
    final.build(library=library)
    if prove_count:
        for name, result in final.trace.items():
            result["count_sites"] = count_sites[name]
    for name in deferred:
        final.trace[name]["deferred"] = "compact_store"
    return final, graphs


def report(result, graph, fusion):
    """Include actual emission decisions, omitting backend expressions."""
    fields = ("storage_bits", "index_checks_removed", "overflow_checks_removed",
              "deferred", "count_sites", "sum_bounds", "reserve", "split", "digits")
    summary = {k: result[k] for k in fields if k in result}
    if fusion:
        entry = summary["fusion"] = {"mode": fusion, "applied": result["fused"]}
        if fusion == "project":
            entry.update(result.get("projection", {}))
        if fusion == "select":
            entry.update(result.get("selection", {}))
        if graph.flow is not None:
            entry["pairs"] = []
            for item in graph.flow:
                pair = {k: v for k, v in item.items() if k != "guards"}
                if "guards" in item:
                    pair["guard_count"] = len(item["guards"])
                entry["pairs"].append(pair)
    return summary
