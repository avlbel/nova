"""Experimental Nova 0.1 compiler. C11 by default, optional Linux x86-64 LLVM."""

import argparse
from collections import Counter
from ranges01 import analyze
from writer01 import string_output
from batches01 import batches
from intervals01 import (Facts, FULL, arithmetic, bounds, check_write, intersect,
                         ranged, scalar, stable, storage)
from compact01 import payload_order, plan_store, birth_plan
from memory01 import container_code, pool_methods, store_methods, write_link
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from syntax01 import Parser, Error, Node, simple, prec


def base(t):
    return t.split("<", 1)[0]


def inner(t):
    return t.split("<", 1)[1][:-1]


def owner(t):
    return base(t) in ("Array", "Pool", "Store")


def unique(t):
    return t.startswith("&mut ")


def deref(t):
    return t[5:] if unique(t) else t[1:] if t.startswith("&") else t


def borrowed(t):
    return t == "String" or t.startswith("&")


def ctype(t):
    t = scalar(t)
    if t.startswith("&"):
        return ctype(deref(t)) + " *"
    if t == "String":
        return "NString"
    if t in simple:
        return {"i32": "int32_t", "bool": "bool", "usize": "size_t"}[t]
    if t == "void":
        return "void"
    if base(t) == "Link" or t.endswith("?"):
        return "NLink"
    if owner(t):
        elem = inner(t)
        depth = 0
        while base(elem) == "Link":
            depth += 1
            elem = inner(elem)
        if elem.endswith("?"):
            return f"{base(t)}_ref_{depth}_{elem[:-1]}"
        return f"{base(t)}_{depth}_{elem}"
    return "S_" + t


@dataclass(frozen=True)
class Value:
    t: str
    c: str
    roots: frozenset = frozenset()
    via: str = ""
    writable: bool = False
    path: tuple = ()


class Compiler:
    def __init__(self, text, opt_ranges=False, *, compact=True, birth=True,
                 opt_scans=False, loop_ir=None, fuse_loops=False, elide_frames=False,
                 static_lanes=False, array_layout=None, array_math=False, _parsed=None):
        if array_math not in (False, True, "inline", "fold"):
            raise ValueError("unexpected array math mode")
        if array_math and array_layout != "reserve":
            raise ValueError("array_math requires reserve layout")
        self.array_math = array_math
        if array_layout not in (None, "offset", "hoist", "auto", "reserve"):
            raise ValueError("unexpected array layout")
        self.array_layout = array_layout
        self.static_lanes = static_lanes
        self.array_moves = {}
        self.elide_frames = elide_frames
        self.fuse_loops = fuse_loops
        if loop_ir not in (None, "portable", "avx2", "auto"):
            raise ValueError("unexpected loop IR backend")
        self.loop_ir = loop_ir
        self.opt_scans = opt_scans
        self.birth = birth
        self.compact = compact
        self.local_lanes = Counter()
        self.opt_ranges = opt_ranges
        # The IR back end shares syntax nodes (including their identities),
        # never the mutable state of the validating compiler.
        self.program = Parser(text).parse() if _parsed is None else _parsed
        self._store_plans = {}
        self.records = self.program.records
        self.entities = self.program.entities
        for name in self.entities:
            if self.records[name].get("key") != "usize":
                raise Error(name, "entity requires key: usize", "E_ENTITY")
        self.fns = self.program.functions
        self.types = {}
        self.text = False
        self.max_bound = 0
        self.lanes = Counter()
        self._proved_scalar_arithmetic = frozenset()
        self.done = {}
        self.info = {}
        self.serial = 0

    def validate(self, t, p, plain=False):
        if ranged(t):
            self.max_bound = max(self.max_bound, bounds(t)[1])
            return
        if t == "String" and not plain:
            self.text = True
            return
        if t in simple or t in self.records:
            return
        if t.endswith("?") and t[:-1] in self.entities:
            return
        if not plain or base(t) == "Link":
            if t.startswith("&") and not deref(t).startswith("&"):
                if deref(t) == "String":
                    raise Error(p, "String is already an immutable view")
                self.validate(deref(t), p)
                return
            if base(t) == "Store" and inner(t) in self.entities:
                self.types[t] = None
                return
            if base(t) in ("Array", "Pool", "Link"):
                if ranged(inner(t)):
                    raise Error(p, "wrap range elements in a struct", "E_RANGE_TYPE")
                self.validate(inner(t), p, t != "Array<String>")
                if owner(t):
                    self.types[t] = None
                return
        raise Error(p, "invalid type " + t)

    def checked_records(self):
        """Check even unused declarations, preserving dependency and error order."""
        seen = set()
        order = []

        def visit(t, path):
            if t not in self.records or t in seen:
                return
            if t in path:
                raise Error(t, "recursive value type")
            for u in self.records[t].values():
                self.validate(u, t, True)
                visit(u, path + [t])
            seen.add(t)
            order.append(t)

        for t in self.records:
            visit(t, [])
        return order

    def declarations(self, peak=None):
        def record(t):
            fields = self.records[t]
            members = (
                "".join(f"{ctype(u)} f_{k};" for k, u in fields.items())
                or "char dummy;"
            )
            return "typedef struct {" + members + "} " + ctype(t) + ";\n"

        code = "".join(record(t) for t in self.record_order)
        if self.text:
            lanes = self.lanes["Array<String>"]
            code += f"#define NOVA_TEXT_LANES {lanes}\n"
            code += Path(__file__).with_name("strings01.h").read_text()
            if any("text_writer" in entry for entry in self.info.values()):
                code += Path(__file__).with_name("writer01.h").read_text()
            if self.opt_ranges and self.opt_scans:
                code += Path(__file__).with_name("scan01.h").read_text()
        for t in self.types:
            if t == "Array<String>":
                continue
            name = ctype(t)
            elem = ctype(inner(t))
            pool = base(t) == "Pool"
            store = base(t) == "Store"
            probe = (self.elide_frames and t == "Array<i32>" and
                     any("fusion" in e for e in self.info.values()))
            count = peak if peak is not None and t == "Array<i32>" else self.lanes[t]
            code += container_code(name, elem, pool, count, store, probe=probe,
                                   offset=bool(self.array_layout and t == "Array<i32>"))
            if store:
                code += store_methods(name, elem)
            if pool:
                code += pool_methods(name, elem)
        layouts = {layout for layout, _ in self.local_lanes}
        if layouts & {"Local", "Birth", "Birth48"}:
            code += "typedef struct { uint32_t slot, generation; } NLocalLink;\n"
        if layouts & {"Index", "Dense"}:
            code += "typedef struct { uint32_t slot; } NIndex;\n"
        for (layout, t), lanes in self.local_lanes.items():
            name = layout + "_" + ctype(t)
            link = "NLocalLink" if layout in ("Local", "Birth", "Birth48") else "NIndex"
            if base(t) == "Array":
                code += container_code(name, link, False, lanes, limit_type="NLink")
                continue
            entity = inner(t)
            elem = layout + "_" + ctype(entity)
            schema = self.records[entity]
            fields = payload_order(schema)
            def member_type(t):
                if ranged(t):
                    return storage(t)
                return ctype(t) if t in simple else link

            members = "".join(f"{member_type(schema[k])} f_{k};" for k in fields)
            code += f"typedef struct {{ size_t f_key, f_id; {members} }} {elem};\n"
            packed = []
            if layout == "Birth48":
                packed = [k for k in fields if schema[k] == entity + "?"]
                members = "".join(f"uint32_t tag_{k};" for k in packed)
                members += "".join(f"uint16_t key_{k};" for k in packed)
                members += "".join(f"{member_type(schema[k])} f_{k};"
                                   for k in fields if k not in packed)
            code += container_code(name, elem, False, lanes, True, layout=layout,
                                   compact_fields=members, limit_type="Slot_" + ctype(t))
            code += store_methods(name, elem, fields, layout, packed)
        if self.max_bound >= 2**32:
            code += f'_Static_assert(SIZE_MAX>=UINT64_C({self.max_bound}),"usize range");\n'
        return code

    def checked_function(self, k, params, ret, body):
        f = Function(self, k, params, ret)
        if not f.block(body, set()) and ret != "void":
            raise Error(self.fns[k][0], "missing return")
        return f

    def _store_plan(self, k):
        """One choice per checked function for both IR and C emission."""
        if not self.compact:
            return None
        if k not in self._store_plans:
            _, params, ret, body = self.fns[k]
            plan = plan_store(params, ret, body, self.records)
            if self.birth:
                plan = birth_plan(plan, params, body, self.records)
            self._store_plans[k] = plan
        return self._store_plans[k]

    def visit(self, k, path):
        if k in path:
            raise Error(k, "recursive call", "E_CYCLE")
        if k in self.done:
            return
        p, params, ret, body = self.fns[k]
        for t in params.values():
            self.validate(t, p)
        if ret != "void":
            self.validate(ret, p)

        # Visit actual calls only. A local may have the name of a function.
        def calls(x):
            if isinstance(x, Node):
                if x.op == "call" and x.args[0].op == "id":
                    yield x.args[0].args[0]
                yield from calls(x.args)
            elif isinstance(x, (tuple, list)):
                for entry in x:
                    yield from calls(entry)

        for dep in sorted(set(calls(body)) & self.fns.keys()):
            self.visit(dep, path + [k])
        f = self.checked_function(k, params, ret, body)
        self.info[k] = dict(
            signature=f'({", ".join(params.values())}) -> {ret}',
            reads=sorted(f.reads),
            writes=sorted(f.writes),
            returns_ref_from=sorted(f.returns),
            may_trap=f.traps,
            unknown_effects=False,
            placement=f.placement,
        )

        self.finish_function(k, params, ret, body, f)

    def finish_function(self, k, params, ret, body, f):
        # Only the experimental, validated interval pass supplies these
        # names. Preserve div/mod, index, range and memory checks.
        if k in self._proved_scalar_arithmetic:
            for index in f.arithmetic_sites:
                f.lines[index] = ""
        if self.static_lanes:
            self.array_moves[k] = f.array_moves
        args = ", ".join(ctype(t) + " v_" + x for x, t in params.items()) or "void"
        self.done[k] = (
            ctype(ret)
            + " fn_"
            + k
            + "("
            + args
            + ") {\n"
            + "\n".join(f.lines)
            + "\n}\n"
        )
        reservations = {}
        guards = analyze(params, ret, body, f.placement, reservations) if self.opt_ranges else None
        batch = None
        if self.opt_ranges and not guards:
            batch = batches(params, ret, body, f.placement, f.local_types)
            if batch:
                guards = batch.guards
                reservations = batch.reserve
        plan = self._store_plan(k)
        writer = None
        if self.opt_ranges and not guards and not plan:
            writer = string_output(params, body, ret, self.fns)
        checks = list(guards) if guards and f.fast else []
        if plan:
            local = Function(self, k, params, ret, plan)
            local.block(body, set())
            checks.extend(f"v_{x} <= UINT32_MAX" for x in plan.bounds)
            if plan.capacity_guard:
                checks.append(plan.capacity_guard)
        elif writer:
            checks.append(f"text_writable(v_{writer})")
            local = Function(self, k, params, ret, writer=writer)
            local.block(body, set())
        else:
            local = f
            # Reuse byte scans for read-only consumers after ordinary validation.
            if (self.opt_ranges and self.opt_scans and not guards
                    and ret == "usize" and "String" in params.values()
                    and all(t in ("String", "usize") for t in params.values())):
                from scan01 import scans
                candidates = scans(params, body)
                if candidates:
                    local = Function(self, k, params, ret, byte_scans=candidates)
                    local.block(body, set())
        if plan or checks or local.scans:
            if batch:
                lines = local.batch_lines(batch)
            else:
                lines = [local.fast.get(i, line) if guards else line
                         for i, line in enumerate(local.lines)]
                # The original counted-loop proof already guards capacity
                # and excludes shared lanes. Publish the exact upper bound once.
                for array, count in reservations.items():
                    index = local.array_sites[array]
                    lines[index] += f"\nv_{array}.frame.stack->top = v_{array}.frame.mark + {count};"
                if reservations:
                    for index in local.push_sites:
                        lines[index] = ""
            prefix = ""
            if checks:
                slow = self.done[k].replace(" fn_" + k + "(", " slow_" + k + "(", 1)
                inputs = ", ".join("v_" + x for x in params)
                prefix = "static " + slow
                fallback = f"slow_{k}({inputs});"
                fallback = "return " + fallback if ret != "void" else fallback + "return;"
                if ret == "void":
                    fallback = "{" + fallback + "}"
                else:
                    fallback = " " + fallback
                lines.insert(0, "if (!(" + " && ".join(checks) + "))" + fallback)
            self.done[k] = (prefix + f"{ctype(ret)} fn_{k}({args}){{\n"
                            + "\n".join(lines) + "\n}\n")
        if plan:
            self.info[k]["compact_store"] = dict(
                entity=plan.entity, layout=plan.layout, guards=checks,
                generation=("id" if plan.layout.startswith("Birth") else
                            "independent" if plan.layout == "Local" else "omitted"),
                derived_id=plan.layout == "Dense",
                payload_order=payload_order(self.records[plan.entity]),
            )
        if local.scans:
            self.info[k]["byte_scans"] = list(local.scans.values())
        if writer:
            self.info[k]["text_writer"] = dict(output=writer, guards=checks)
        if self.opt_ranges:
            self.info[k]["range_guards"] = guards or []
            if reservations:
                self.info[k]["reservations"] = reservations
            if batch:
                self.info[k]["proved_arithmetic"] = sum(
                    key in batch.safe for key in f.arithmetic_sites.values())

        if self.loop_ir:
            from dataclasses import asdict
            from loopir01 import recognize
            from loopcode01 import emit
            loop = recognize(params, ret, body)
            if loop:
                self.info[k]["loop_ir"] = asdict(loop)
                self.done[k] = emit(loop, params, self.loop_ir, k, ctype(ret), args, self.done[k])

        if self.fuse_loops:
            from fusion01 import pipeline, emit_fused
            chain = pipeline(params, ret, body, self.fns)
            if chain:
                self.info[k]["fusion"] = chain.describe()
                if self.elide_frames:
                    self.info[k]["fusion"]["empty_frames"] = len(chain.sites)
                self.done[k] = emit_fused(chain, k, self.loop_ir, self.done[k],
                                          elide=self.elide_frames)

            elif not (guards or plan or checks or local.scans):
                from recordfusion01 import lower as fuse_records
                merged = fuse_records(params, ret, body, self.records, f)
                if merged:
                    self.info[k]["record_fusion"] = True
                    self.done[k] = (f"void fn_{k}({args}) {{\n"
                                    + "\n".join(merged) + "\n}\n")

        if (self.array_layout in ("auto", "hoist", "reserve") and not (plan or checks or local.scans)
                and "loop_ir" not in self.info[k] and "fusion" not in self.info[k]):
            from arrays01 import specialize
            specialize(self, k, f, args)

    def check_module(self, library):
        if not library and (
            "main" not in self.fns or self.fns["main"][1:3] != ({}, "i32")
        ):
            raise Error("main", "expected fn main() -> i32")
        for k in self.fns:
            self.visit(k, [])
        self.record_order = self.checked_records()

    def build(self, library=False):
        self.check_module(library)
        bodies, peak = self.done.values(), None
        if self.static_lanes:
            from lanes01 import lower
            bodies, peak = lower(self, library)
        runtime = Path(__file__).with_name("runtime01.h").read_text()
        loops = [e["loop_ir"] for e in self.info.values() if "loop_ir" in e]
        fused = any("fusion" in e for e in self.info.values())
        if self.loop_ir in ("avx2", "auto") and (loops or fused):
            from loopcode01 import prologue
            runtime += prologue(any(plan["op"] == "filter" for plan in loops))
        return (
            runtime
            + self.declarations(peak)
            + "".join(bodies)
            + ("" if library else "int main(void){return fn_main();}\n")
        )


class Function:
    track_statements = False

    def __init__(self, comp, k, params, result, local=None, *, writer=None, byte_scans=None):
        self.local = local
        self.comp = comp
        self.params = params
        self.result = result
        self.env = {
            x: Value(t, "v_" + x, frozenset([x]), x, unique(t))
            for x, t in params.items()
        }
        self.lines = []
        self.writer = writer
        self.scans = byte_scans or {}
        if writer and comp.opt_scans:
            from scan01 import scans
            self.scans = scans(params, comp.fns[k][3])
        if self.scans:
            for plan in self.scans.values():
                if len(plan["stops"]) == 4:
                    self.emit(f"#ifdef NOVA_SCAN_AVX2\nNMatches {plan['cache']} = {{0}};\n#endif")
        if writer:
            self.emit(f"NTextWriter out = text_begin(v_{writer});")
        self.local_types = []
        self.array_sites = {}
        self.clear_sites = {}
        self.push_sites = set()
        self.statement_lines = {}
        self.buffer_sites = {}
        self.buffer_pushes = {}
        self.arithmetic_sites = {}
        self.index_sites = {}
        self.contract_sites = {}
        self.fast = {}  # Alternative lines used only after whole-function proof.
        self.reads = set()
        self.writes = set()
        self.returns = set()
        self.moved = set()
        self.array_moves = []
        self.pending = []
        self.loops = []
        self.traps = False
        self.frames = []
        self.placement = []
        self.loop_frames = []
        self.facts = Facts()
        self.intervals = {}
        for name, t in params.items():
            if ranged(t):
                check_write(t, FULL, "v_" + name, comp.fns[k][0], self.guard)

    def batch_lines(self, batch):
        # Keep all index checks and any arithmetic sites without a proof.
        lines = list(self.lines)
        for k, size in batch.reserve.items():
            if k in batch.reset:
                index = self.clear_sites[k]
            else:
                index = self.array_sites[k]
            lines[index] += f'\nresize_frame(v_{k}.frame,{size},"batch");'
        for i in self.push_sites:
            lines[i] = ""
        for i, expr in self.arithmetic_sites.items():
            if expr in batch.safe:
                lines[i] = ""
        return lines

    def ct(self, t):
        if self.local:
            if t == self.local.entity + "?":
                return self.local.link
            if owner(t) or t == self.local.entity:
                return self.local.layout + "_" + ctype(t)
        return ctype(t)

    def snapshot(self, v, h):
        if self.local:
            return f"snapshot_{self.ct(v.t)}(&{v.c},{h})"
        return f"{v.c}.data[({h}).slot].value"

    def unwind(self, start=0):
        # The emitted move clears the source frame, so either branch can
        # move an owner without requiring path-specific cleanup here.
        if start == 0 and self.writer:
            self.emit(f"text_finish(v_{self.writer},out);")
        for frame in reversed(self.frames[start:]):
            for k in reversed(frame):
                self.close(self.env[k])

    def close(self, v):
        if v.t == "Array<String>":
            self.emit(f"text_close(&{v.c});")
        else:
            self.emit(f"leave_frame(&{v.c}.frame);")

    def open_owner(self, t, p, parent=None, capacity=None):
        self.traps = True
        if not parent:
            if self.local:
                self.comp.local_lanes[self.local.layout, t] += 1
            else:
                self.comp.lanes[t] += 1
        stack = f"v_{parent}.frame.stack" if parent else "NULL"
        self.placement.append(dict(site=p, type=t, above=parent))
        if t == "Array<String>":
            stack = f"&v_{parent}" if parent else "NULL"
            self.placement[-1]["layout"] = "utf8+u32"
        if capacity is not None:
            stack += "," + self.value(capacity, "usize").c
        return self.temp(t, f'open_{self.ct(t)}({stack},"{p}")')

    def frozen_parent(self, t, remaining):
        # Only the first owner in a nested scope can borrow a lane.
        # It cannot escape, and neither the parent nor a derived alias
        # may be used for the rest of the nested scope.
        if len(self.frames) < 2 or self.frames[-1] or owner(self.result):
            return None
        for k in reversed(self.frames[-2]):
            v = self.env[k]
            if v.t != t or k in self.moved:
                continue
            if any(
                name in remaining and b.roots & v.roots for name, b in self.env.items()
            ):
                continue
            return k
        return None

    def emit(self, s):
        self.lines.append(s)

    def temp(self, t, c, roots=frozenset(), path=()):
        self.comp.serial += 1
        name = "t" + str(self.comp.serial)
        self.emit(f"{self.ct(t)} {name} = {c};")
        return Value(t, name, roots, path=path)

    def guard(self, cond, msg, p):
        self.traps = True
        self.emit(f'check({cond},"{msg}","{p}");')

    def require(self, t, u, p):
        if t != u:
            raise Error(p, f"expected {u}, got {t}")

    def lookup(self, x, p):
        if x not in self.env:
            raise Error(p, "unknown variable " + x)
        if x in self.moved:
            raise Error(p, "use after move: " + x, "E_MOVE")
        return self.env[x]

    def touch(self, v, write, p, append=False):
        # A known field or constant subscript can disprove overlap. An
        # unknown subscript must conservatively overlap every element.

        if write and not v.writable:
            raise Error(p, "immutable destination", "E_MUT")
        for root in v.roots:
            if root in self.params:
                (self.writes if write else self.reads).add(root)
        for k, b in [
            (k, b)
            for k, b in self.env.items()
            if k in self.live and k not in self.moved and k != v.via
        ] + [("", b) for b in self.pending]:
            if borrowed(b.t) and v.roots & b.roots and (write or unique(b.t)):
                if append and b.t == "String":
                    continue
                if any(x != y and None not in (x, y) for x, y in zip(v.path, b.path)):
                    continue
                if append and b.path and b.path[0] != "len":
                    continue
                raise Error(
                    p, "overlapping access through " + (k or "argument"), "E_BORROW"
                )

    def guess(self, x):
        a = x.args
        if x.op == "id":
            return self.lookup(a[0], x.pos).t
        if x.op == "string":
            return "String"
        if x.op == "literal":
            return "bool" if a[0] in ("true", "false") else None
        if x.op == "unary":
            return "bool" if a[0] == "!" else "i32" if a[0] == "-" else None
        if x.op == "binary":
            return "bool" if prec[a[0]] <= 4 else self.guess(a[1]) or self.guess(a[2])
        if x.op in ("field", "index"):
            u = deref(self.guess(a[0]) or "")
            if x.op == "index":
                return inner(u) if base(u) == "Array" else None
            if base(u) == "Array" or u == "String":
                return "usize"
            return self.comp.records.get(u, {}).get(a[1])
        if x.op == "call" and a[0].op == "field":
            return {"byte": "usize", "slice": "String", "slice_bytes": "String"}.get(a[0].args[1])
        if x.op == "call" and a[0].op == "id":
            fn = self.comp.fns.get(a[0].args[0])
            return fn[2] if fn else None

    def place(self, x):
        p = x.pos
        a = x.args
        if x.op == "id":
            v = self.lookup(a[0], p)
            if v.t.startswith("&"):
                return Value(
                    deref(v.t), "(*" + v.c + ")", v.roots, v.via, unique(v.t), v.path
                )
            return v
        if x.op not in ("field", "index"):
            raise Error(p, "expected place")
        v = self.place(a[0])
        if x.op == "index":
            if base(v.t) != "Array":
                raise Error(p, "index needs array")
            self.pending.append(Value("&" + v.t, "", v.roots))
            i = self.value(a[1], "usize")
            self.pending.pop()
            self.traps = True
            index = self.temp("usize", f'index_of({i.c},{v.c}.len,"{p}")')
            self.fast[len(self.lines) - 1] = f"size_t {index.c} = {i.c};"
            self.index_sites[len(self.lines) - 1] = id(x)
            offset = int(a[1].args[0]) if a[1].op == "literal" else None
            if v.t == "Array<String>":
                return Value("String", f"text_at(&{v.c},{index.c})", v.roots,
                             v.via, False, v.path + (offset,))
            return Value(
                inner(v.t),
                f"{v.c}.data[{index.c}]",
                v.roots,
                v.via,
                v.writable,
                v.path + (offset,),
            )
        if base(v.t) == "Array" and a[1] == "len":
            return Value(
                "usize", "out.len" if self.writer == v.via else v.c + ".len",
                v.roots, v.via, False, v.path + ("len",)
            )
        t = self.comp.records.get(v.t, {}).get(a[1])
        if not t:
            raise Error(p, "unknown field " + a[1])
        return Value(
            t, v.c + ".f_" + a[1], v.roots, v.via, v.writable, v.path + (a[1],)
        )

    def value(self, x, want=None, *, checked_by_callee=False):
        v = self.eval(x, want if x.op == "binary" else scalar(want))
        if want:
            self.require(scalar(v.t), scalar(want), x.pos)
        if scalar(v.t) == "usize":
            key = stable(x, self.env)
            interval = self.intervals.get(id(x), bounds(v.t))
            if x.op == "literal":
                interval = (int(x.args[0]),) * 2
            if key:
                interval = intersect(interval, self.facts.known.get(key, FULL))
            if ranged(want):
                before = len(self.lines)
                interval = check_write(want, interval, v.c, x.pos, self.guard,
                                       checked_by_callee=checked_by_callee)
                if len(self.lines) > before:
                    self.contract_sites[before] = id(x)
            self.intervals[id(x)] = interval
            # An inferred copy has the arithmetic type, never an implicit contract.
            v = Value(want or "usize", v.c)
        if v.t == "void":
            raise Error(x.pos, "expected value")
        return v

    def eval(self, x, want=None):
        p = x.pos
        a = x.args
        if x.op == "none":
            if (
                not want
                or not want.endswith("?")
                or want[:-1] not in self.comp.entities
            ):
                raise Error(p, "none needs an entity handle type", "E_ENTITY")
            if self.ct(want) == "NIndex":
                return Value(want, "(NIndex){UINT32_MAX}")
            return Value(want, f"({self.ct(want)}){{0}}")
        if x.op == "string":
            self.comp.text = True
            raw = a[0]
            encoded = "".join(f"\\{byte:03o}" for byte in raw)
            return self.temp("String", f'(NString){{(const uint8_t *)"{encoded}",{len(raw)}}}')
        if x.op == "field" and self.guess(a[0]) == "String":
            if a[1] not in ("len", "byte_len"):
                raise Error(p, "unknown string field " + a[1])
            text = self.value(a[0], "String").c
            if a[1] == "byte_len":
                return self.temp("usize", text + ".len")
            fast = self.comp.opt_ranges and self.comp.opt_scans
            name = "scan_text_len" if fast else "text_len"
            return self.temp("usize", f"{name}({text})")
        if x.op == "field" and a[0].op == "call":
            obj = self.value(a[0])
            field = self.comp.records.get(obj.t, {}).get(a[1])
            if not field:
                raise Error(p, "unknown field " + a[1])
            return self.temp(field, f"{obj.c}.f_{a[1]}")
        if x.op == "literal":
            s = a[0]
            if s in ("true", "false"):
                return Value("bool", s)
            t = "usize" if want == "usize" else "i32"
            if len(s) > 100 or int(s) > (2**64 - 1 if t == "usize" else 2147483647):
                raise Error(p, "literal out of range")
            if t == "usize":
                self.emit(
                    f'_Static_assert(UINT64_C({int(s)})<=SIZE_MAX,"usize literal");'
                )
                return Value(t, f"((size_t)UINT64_C({int(s)}))")
            return Value(t, str(int(s)))
        if x.op == "unary":
            op, b = a
            if op.startswith("&"):
                place = self.place(b)
                if place.t == "String":
                    raise Error(p, "String is already an immutable view")
                self.touch(place, unique(op), p)
                return self.temp(op + place.t, "&" + place.c, place.roots, place.path)
            if op == "!":
                return self.temp("bool", "!" + self.value(b, "bool").c)
            if b.op == "literal" and b.args[0] == "2147483648":
                return Value("i32", "INT32_MIN")
            v = self.value(b, "i32")
            self.traps = True
            return self.temp("i32", f'narrow(-(int64_t){v.c},"{p}")')
        if x.op == "binary":
            return self.binary(x, want)
        if x.op == "record":
            t, fields = a
            schema = self.comp.records.get(t)
            if schema is None or sorted(k for k, _ in fields) != sorted(schema):
                raise Error(p, "bad record fields " + t)
            parts = [".f_" + k + "=" + self.value(b, schema[k]).c for k, b in fields]
            return self.temp(t, "(" + self.ct(t) + "){" + (",".join(parts) or "0") + "}")
        if x.op == "init":
            t = a[0]
            self.comp.validate(t, p)
            if owner(t):
                return self.open_owner(t, p, capacity=a[1] if len(a) > 1 else None)
            return Value(t, "(NLink){0}")
        if x.op == "call":
            return self.call(x)
        if x.op == "id":
            v = self.lookup(a[0], p)
            if v.t == "String":
                self.reads.update(v.roots & self.params.keys())
                return v
            if owner(v.t) or v.t.startswith("&"):
                if v.t.startswith("&"):
                    for pending in self.pending:
                        if v.roots & pending.roots and (
                            unique(v.t) or unique(pending.t)
                        ):
                            raise Error(p, "overlapping arguments", "E_BORROW")
                else:
                    self.touch(v, False, p)
                if unique(v.t) or owner(v.t):
                    if any(a[0] in loop for loop in self.loops):
                        raise Error(p, "move across loop", "E_MOVE")
                    if unique(v.t) and deref(v.t) == "Array<String>":
                        self.touch(v, True, p)
                    if owner(v.t):
                        self.touch(Value(v.t, v.c, v.roots, v.via, True), True, p)
                    self.moved.add(a[0])
                result = self.temp(
                    v.t, v.c, v.roots if v.t.startswith("&") else frozenset(), v.path
                )
                if owner(v.t):
                    if self.comp.static_lanes and v.t == "Array<i32>":
                        self.array_moves.append(x)
                    self.emit(f"{v.c}.frame.stack=NULL;")
                return result
        v = self.place(x)
        self.touch(v, False, p)
        if v.t == "String":
            return self.temp(v.t, v.c, v.roots, v.path)
        return self.temp(v.t, v.c)

    def binary(self, x, want):
        p = x.pos
        op, l, r = x.args
        if op in ("&&", "||"):
            left = self.value(l, "bool")
            out = self.temp("bool", left.c)
            self.emit("if (" + ("!" if op == "||" else "") + out.c + "){")
            b = self.value(r, "bool")
            self.emit(out.c + "=" + b.c + ";}")
            return out
        hint = self.guess(l) or self.guess(r) or (want if prec[op] > 4 else None)
        left = self.value(l, scalar(hint))
        t = left.t
        if t == "String":
            if op not in ("==", "!="):
                raise Error(p, "strings support == and !=")
            self.pending.append(left)
            right = self.value(r, t)
            self.pending.pop()
            negate = "!" if op == "!=" else ""
            return self.temp("bool", f"{negate}text_equal({left.c},{right.c})")
        right = self.value(r, t)
        if t not in ("usize", "i32") and not (t == "bool" and op in ("==", "!=")):
            raise Error(p, "invalid operands")
        a, b = left.c, right.c
        if prec[op] <= 4:
            return self.temp("bool", f"{a} {op} {b}")
        if t == "usize":
            lhs, rhs = self.intervals[id(l)], self.intervals[id(r)]
            ordered = (stable(l, self.env), stable(r, self.env)) in self.facts.ge
            lo, hi = arithmetic(op, lhs, rhs, ordered)
            # Only successful evaluations reach a write. Preserve checked usize
            # semantics even when the destination would fit after wrapping.
            if hi < 0 or lo > FULL[1] or (op in ("/", "%") and rhs[1] == 0):
                if ranged(want) or ranged(self.guess(l)) or ranged(self.guess(r)):
                    if op in ("/", "%"):
                        raise Error(p, "zero divisor", "E_RANGE_WRITE")
                    raise Error(p, f"usize result outside bounds: {lo}..{hi}", "E_RANGE_WRITE")
            self.intervals[id(x)] = intersect(FULL, (lo, hi))
            if op in ("/", "%") and rhs[0] > 0:
                return self.temp(t, f"{a} {op} {b}")
            if (op == "-" and lo >= 0) or (op in ("+", "*") and hi < 2**32):
                return self.temp(t, f"{a} {op} {b}")
        self.traps = True
        if op in ("/", "%"):
            self.guard(f"{b}!=0", "zero divisor", p)
            if t == "i32":
                self.guard(f"!({a}==INT32_MIN && {b} == -1)", "overflow", p)
        elif t == "i32":
            return self.temp(t, f'narrow((int64_t){a} {op} {b},"{p}")')
        else:
            self.guard(
                {
                    "+": f"{a}<=SIZE_MAX-{b}",
                    "-": f"{a}>={b}",
                    "*": f"{b}==0 || {a}<=SIZE_MAX/{b}",
                }[op],
                "overflow",
                p,
            )
            self.arithmetic_sites[len(self.lines) - 1] = id(x)
            self.fast[len(self.lines) - 1] = ""
        return self.temp(t, f"{a} {op} {b}")

    def call(self, x):
        p = x.pos
        head, arguments = x.args
        if head.op == "field":
            obj, method = head.args
            if self.guess(obj) == "String":
                text = self.value(obj, "String")
                self.pending.append(text)
                self.traps = True
                if method == "byte" and len(arguments) == 1:
                    i = self.value(arguments[0], "usize")
                    self.pending.pop()
                    return self.temp("usize", f'{text.c}.data[index_of({i.c},{text.c}.len,"{p}")]')
                if method in ("slice", "slice_bytes") and len(arguments) == 2:
                    lo, hi = [self.value(arg, "usize").c for arg in arguments]
                    self.pending.pop()
                    return self.temp("String", f'text_{method}({text.c},{lo},{hi},"{p}")',
                                     text.roots, text.path)
                raise Error(p, "expected byte(index), slice(start, end) or slice_bytes(start, end)")
            return self.method(self.place(head.args[0]), head.args[1], arguments, p)
        if head.op != "id" or head.args[0] not in self.comp.fns:
            raise Error(p, "unknown function (effects: unknown)", "E_UNKNOWN")
        name = head.args[0]
        _, params, t, _ = self.comp.fns[name]
        if len(params) != len(arguments):
            raise Error(p, "wrong argument count")
        before = len(self.pending)
        values = {}
        for (k, u), arg in zip(params.items(), arguments):
            v = self.value(arg, u, checked_by_callee=True)
            values[k] = v
            if borrowed(u):
                self.pending.append(v)
        del self.pending[before:]
        info = self.comp.info[name]
        self.traps |= info["may_trap"]
        roots = set()
        for k in info["returns_ref_from"]:
            roots.update(values[k].roots)
        for group, key in [(self.reads, "reads"), (self.writes, "writes")]:
            for k in info[key]:
                group.update(values[k].roots & self.params.keys())
        c = "fn_" + name + "(" + ",".join(v.c for v in values.values()) + ")"
        if owner(t):
            # A previous invocation's result may still occupy a lane.
            # At most one extra live result per syntactic call site:
            # no recursion, owner reassignment or escapes via fields.
            self.comp.lanes[t] += 1
        if t != "void":
            return self.temp(t, c, frozenset(roots))
        self.emit(c + ";")
        return Value("void", "")

    def method(self, v, m, args, p):
        if base(v.t) == "Store":
            return self.store_method(v, m, args, p)
        if not owner(v.t) or len(args) != 1:
            raise Error(p, "expected container method with one argument")
        t = inner(v.t)
        link = "Link<" + t + ">"
        b = v.c
        array = base(v.t) == "Array"
        extend = v.t == "Array<String>" and m == "append_last"
        if not extend and m not in (
            ("push", "remove", "truncate")
            if array
            else ("insert", "remove", "has", "get", "get_mut")
        ):
            raise Error(p, "unknown method " + m)
        self.pending.append(Value("&" + v.t, "", v.roots))
        param = t if extend or m in ("push", "insert") else ("usize" if array else link)
        a = self.value(args[0], param).c
        self.pending.pop()
        self.touch(v, False, p, m == "push")
        if m not in ("has", "get"):
            self.touch(v, True, p, m == "push")
        if v.t == "Array<String>":
            self.traps = True
            if self.writer == v.via:
                self.emit(f'write_{m}(&out,{a},"{p}");')
            else:
                self.emit(f'text_{m}(&{b},{a},"{p}");')
            return Value("void", "")
        if array:
            n = b + ".len"
            if m == "push":
                self.traps = True
                self.emit(f'resize_frame({b}.frame,{n}+1,"{p}");')
                self.push_sites.add(len(self.lines) - 1)
                if v.t == "Array<i32>":
                    self.buffer_pushes[p] = len(self.lines) - 1
                self.fast[len(self.lines) - 1] = f"{b}.frame.stack->top = {n}+1;"
                self.emit(f"{b}.data[{n}++]={a};")
            elif m == "truncate":
                self.guard(f"{a}<={n}", "truncate", p)
                self.emit(f"{n}={a};")
            else:
                self.guard(f"{a}<{n}", "remove", p)
                self.emit(
                    f"--{n};memmove({b}.data+{a},{b}.data+{a}+1,({n}-{a})*sizeof({b}.data[0]));"
                )
            if m != "push":
                self.emit(f'resize_frame({b}.frame,{n},"{p}");')
                if m == "truncate":
                    self.clear_sites[v.via] = len(self.lines) - 1
            return Value("void", "")
        if m == "insert":
            self.traps = True
            return self.temp(link, f'insert_{self.ct(v.t)}(&{b},{a},"{p}")')
        if m in ("has", "remove"):
            return self.temp("bool", f"{m}_{self.ct(v.t)}(&{b},{a})")
        self.guard(f"has_{self.ct(v.t)}(&{b},{a})", "invalid link", p)
        return self.temp(
            ("&" if m == "get" else "&mut ") + t,
            f"&{b}.data[({a}).slot].value",
            v.roots,
        )

    def replace_string(self, target, rhs, p):
        # A longer replacement may shift the entire suffix. Require exclusive
        # access to the whole owner, even for statically different indexes.
        array, subscript = target.args
        v = self.place(array)
        self.require(v.t, "Array<String>", p)
        self.pending.extend([rhs, Value("&" + v.t, "", v.roots)])
        i = self.value(subscript, "usize")
        self.pending.pop()
        self.touch(v, True, p)
        self.pending.pop()
        self.traps = True
        self.emit(f'text_replace(&{v.c},{i.c},{rhs.c},"{p}");')

    def store_method(self, v, method, args, p):
        entity = inner(v.t)
        handle = entity + "?"
        types = {
            "create": [entity],
            "find": ["usize"],
            "has": [handle],
            "read": [handle],
            "delete": [handle],
        }
        if method.startswith("set_"):
            field = method[4:]
            if field == "key":
                raise Error(p, "cannot change store key", "E_ENTITY")
            schema = self.comp.records[entity]
            if field in schema:
                types[method] = [handle, schema[field]]
        if method not in types or len(args) != len(types[method]):
            raise Error(p, "invalid Store operation or arity: " + method)
        self.pending.append(Value("&" + v.t, "", v.roots))
        values = [self.value(x, t).c for x, t in zip(args, types[method])]
        self.pending.pop()
        self.touch(v, False, p)
        if method not in ("find", "has", "read"):
            self.touch(v, True, p)
        name, obj, a = self.ct(v.t), v.c, values[0]
        if method in ("has", "delete"):
            return self.temp("bool", f"{method}_{name}(&{obj},{a})")
        if method in ("create", "find"):
            self.traps = True
            return self.temp(handle, f'{method}_{name}(&{obj},{a},"{p}")')
        self.guard(f"has_{name}(&{obj},{a})", "invalid entity handle", p)
        slot = f"{obj}.data[({a}).slot].value"
        if method == "read":
            return self.temp(entity, self.snapshot(v, a))
        if self.local and self.local.layout == "Birth48" and schema[field] == handle:
            self.emit(write_link(slot, field, values[1]))
        else:
            self.emit(f"{slot}.f_{field}={values[1]};")
        return Value("void", "")

    def condition(self, expr):
        # Bindings are allowed only as terms of a top-level conjunction.
        # Each successful lookup copies the value before the next term runs.
        def terms(node):
            if node.op == "binary" and node.args[0] == "&&":
                yield from terms(node.args[1])
                yield from terms(node.args[2])
            else:
                yield node

        parts = list(terms(expr))
        if not any(x.op == "bind" for x in parts):
            return self.value(expr, "bool"), []
        names = []
        ok = self.temp("bool", "true")
        for term in parts:
            if term.op != "bind":
                self.emit(f"if ({ok.c}){{")
                cond = self.value(term, "bool")
                self.emit(f"{ok.c}={cond.c};}}")
                continue
            k, index = term.args
            if k in self.env:
                raise Error(term.pos, "shadowing " + k)
            if index.op != "index" or index.args[0].op != "id":
                raise Error(term.pos, "expected store[handle]", "E_ENTITY")
            store = self.place(index.args[0])
            if base(store.t) != "Store":
                raise Error(term.pos, "expected Store", "E_ENTITY")
            t = inner(store.t)
            snapshot = self.temp(t, f"({self.ct(t)}){{0}}")
            self.emit(f"if ({ok.c}){{")
            self.pending.append(Value("&" + store.t, "", store.roots))
            handle = self.value(index.args[1], t + "?")
            self.pending.pop()
            self.touch(store, False, term.pos)
            self.emit(f"{ok.c}=has_{self.ct(store.t)}(&{store.c},{handle.c});")
            self.emit(
                f"if ({ok.c}) {snapshot.c}={self.snapshot(store, handle.c)};}}"
            )
            self.env[k] = Value(t, snapshot.c, frozenset([k]), k)
            names.append(k)
        return ok, names

    def scan(self, plan):
        i, s = "v_" + plan["index"], "v_" + plan["text"]
        stops = plan["stops"]
        self.emit("#ifdef NOVA_SCAN_AVX2")
        if len(stops) == 1:
            self.emit(f"{i}=scan_one({s},{i},{stops[0]});")
        elif len(stops) == 2:
            args = ",".join(map(str, stops))
            self.emit(f"{i}=scan_pair_below({s},{i},{args},{plan['below']});")
        else:
            args = ",".join(map(str, stops))
            self.emit(f"{i}=scan_four({s},{i},&{plan['cache']},{args});")
            self.emit(f"if({i}<{s}.len && {s}.data[{i}]=={stops[-1]}){{")
            self.unwind()
            self.emit("return false;}")
        self.emit("#else")

    def block(self, body, after):
        owned = [] if self.frames else [k for k, t in self.params.items() if owner(t)]
        self.frames.append(owned)
        saved = self.env.copy()
        live_after = self.live if hasattr(self, "live") else set()
        exits = False
        suffix = [after]
        for statement in reversed(body):
            suffix.append(suffix[-1] | set(statement.names()))
        for i, s in enumerate(body):
            start_line = len(self.lines)
            p = s.pos
            a = s.args
            future = suffix[len(body) - 1 - i]
            # The next suffix already includes this statement and the
            # enclosing continuation. Loop bodies also see the back edge.
            self.live = suffix[len(body) - i]
            if exits:
                raise Error(p, "unreachable statement")
            if s.op in ("var", "let"):
                k, t, r = a
                if k in self.env:
                    raise Error(p, "shadowing " + k)
                if t:
                    self.comp.validate(t, p)
                if r.op == "init" and base(r.args[0]) in ("Array", "Pool"):
                    u = r.args[0]
                    self.comp.validate(u, p)
                    if t:
                        self.require(u, t, p)
                    v = self.open_owner(
                        u,
                        p,
                        self.frozen_parent(
                            u, set().union(*(row.names() for row in body[i + 1 :]))
                        ),
                    )
                else:
                    v = self.value(r, t)
                t = v.t
                if s.op == "let" and scalar(t) == "usize":
                    self.facts.known[(k,)] = self.intervals[id(r)]
                c = "v_" + k
                self.emit(f"{self.ct(t)} {c}={v.c};")
                if t == "Array<i32>":
                    self.buffer_sites[p] = len(self.lines) - 1
                self.local_types.append(t)
                if owner(t):
                    self.array_sites[k] = len(self.lines) - 1
                    owned.append(k)
                self.env[k] = Value(
                    t,
                    c,
                    v.roots if borrowed(t) else frozenset([k]),
                    k,
                    unique(t) or s.op == "var",
                    v.path,
                )
            elif s.op == "assign":
                l, r = a
                if (
                    l.op == "id"
                    and l.args[0] in self.env
                    and self.env[l.args[0]].t.startswith("&")
                ):
                    raise Error(p, "reference rebinding unsupported")
                rhs = self.value(r, self.guess(l))
                if l.op == "index" and rhs.t == "String":
                    self.replace_string(l, rhs, p)
                    continue
                dest = self.place(l)
                if dest.t == "String":
                    raise Error(p, "String is immutable", "E_MUT")
                if owner(dest.t):
                    raise Error(p, "owner reassignment unsupported")
                self.require(rhs.t, dest.t, p)
                self.touch(dest, True, p)
                self.emit(dest.c + "=" + rhs.c + ";")
            elif s.op == "do":
                discarded = self.eval(a[0])
                if owner(discarded.t):
                    self.close(discarded)
            elif s.op == "return":
                if a[0] is None:
                    self.require("void", self.result, p)
                    self.unwind()
                    self.emit("return;")
                else:
                    v = self.value(a[0], self.result)
                    if v.t == "String":
                        if any(not borrowed(self.params.get(k, "")) for k in v.roots):
                            raise Error(p, "string escapes local storage", "E_ESCAPE")
                        self.returns.update(v.roots)
                    elif v.t.startswith("&"):
                        if not v.roots or any(
                            not self.params.get(k, "").startswith("&") for k in v.roots
                        ):
                            raise Error(
                                p, "reference escapes local storage", "E_ESCAPE"
                            )
                        self.returns.update(v.roots)
                    self.unwind()
                    self.emit("return " + v.c + ";")
                exits = True
            elif s.op in ("continue", "break"):
                if not self.loops:
                    raise Error(p, "outside loop")
                self.unwind(self.loop_frames[-1])
                self.emit(s.op + ";")
                exits = True
            elif s.op == "if":
                parent = self.facts
                cond, bindings = self.condition(a[0])
                self.emit("if(" + cond.c + "){")
                old = self.moved.copy()
                self.facts = parent.branch(a[0], True, self.env, self.intervals)
                yes = self.block(a[1], future)
                for key in bindings:
                    del self.env[key]
                moved = self.moved
                self.moved = old
                self.emit("}else{")
                self.facts = parent.branch(a[0], False, self.env, self.intervals)
                no = self.block(a[2], future)
                self.facts = parent
                self.emit("}")
                self.moved |= moved
                exits = yes and no
            else:
                scan = self.scans.get(id(s))
                if scan and self.env[scan["index"]].t != "usize":
                    del self.scans[id(s)]
                    scan = None
                if scan:
                    self.scan(scan)
                self.loops.append(set(self.env))
                self.loop_frames.append(len(self.frames))
                self.emit("for(;;){")
                bindings = []
                parent = self.facts
                if a[0]:
                    cond, bindings = self.condition(a[0])
                    self.emit("if(!" + cond.c + ")break;")
                self.facts = parent.branch(a[0], True, self.env, self.intervals)
                self.block(a[1], self.live)
                self.facts = parent
                for key in bindings:
                    del self.env[key]
                self.emit("}")
                self.loops.pop()
                self.loop_frames.pop()
                if scan:
                    self.emit("#endif")

                def breaks(rows):
                    return any(
                        r.op == "break"
                        or (r.op == "if" and (breaks(r.args[1]) or breaks(r.args[2])))
                        for r in rows
                    )

                exits = s.op == "loop" and not breaks(a[1])
            if ((self.comp.array_math and s.op in ("var", "while")) or
                    self.track_statements or
                    (self.comp.fuse_loops and s.op in ("var", "while", "do", "assign"))):
                self.statement_lines[id(s)] = start_line, len(self.lines)
        if not exits:
            self.unwind(len(self.frames) - 1)
        self.frames.pop()
        self.env = saved
        self.moved.intersection_update(saved)
        self.live = live_after
        return exits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", type=Path)
    group = parser.add_mutually_exclusive_group()
    parser.add_argument("--backend", choices=("c11", "llvm"), action="append",
                        help="C11 by default or experimental LLVM for Linux x86-64")
    parser.add_argument("--stack-capacity", type=int, action="append", metavar="ELEMENTS",
                        help="limit the LLVM root array in elements")
    group.add_argument("--emit-llvm", action="store_true", help="print LLVM IR with --backend llvm")
    group.add_argument("--object", action="store_true", help="write a PIC object with --backend llvm -o FILE")
    for flag in ["check", "emit-c", "inspect"]:
        group.add_argument("--" + flag, action="store_true")
    parser.add_argument(
        "--library",
        action="store_true",
        help="allow missing main for checking, inspection, source or object output",
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--opt-ranges",
        action="store_true",
        help="specialize proved counted loops with a checked fallback",
    )
    modes.add_argument("--opt-ir", action="store_true",
                       help="enable experimental structured IR with local Store specialization")
    parser.add_argument("--ir-count", action="store_true",
                        help="prove conditional unit counts with --opt-ir, with or without stream")
    parser.add_argument("--ir-sum", action="store_true",
                        help="guard bounded sums by target capacity with --opt-ir")
    parser.add_argument("--ir-reserve", choices=("plain", "view"), action="append",
                        help="try a single stack reservation in separate loops with --opt-ir")
    parser.add_argument("--ir-fusion", choices=("lookup", "stream", "project"), action="append",
                        help="try a table fold, stream forwarding or record projections with --opt-ir")
    parser.add_argument("--ir-split", action="store_true",
                        help="try a frame-free hot path with --opt-ir --ir-fusion stream")
    parser.add_argument("--no-ir-pack", action="store_true",
                        help="disable local array packing with --opt-ir")
    parser.add_argument("--no-ir-eliminate", action="store_true",
                        help="disable removal of proven checks with --opt-ir")
    parser.add_argument("--no-compact", action="store_true",
                        help="disable automatic local Store specialization")
    args = parser.parse_args()
    if args.backend and len(args.backend) != 1:
        parser.error("choose only one --backend")
    native = args.backend == ["llvm"]
    if native:
        if args.emit_c or args.opt_ir or args.opt_ranges or args.no_compact:
            parser.error("--backend llvm excludes C emission and C optimization flags")
        if args.object and not args.o:
            parser.error("--object requires -o FILE")
        if args.stack_capacity:
            if len(args.stack_capacity) != 1:
                parser.error("choose only one --stack-capacity")
            args.stack_capacity = args.stack_capacity[0]
            if not 1 <= args.stack_capacity < 2**32:
                parser.error("--stack-capacity must be in 1..4294967295 elements")
    elif args.emit_llvm or args.object or args.stack_capacity:
        parser.error("--emit-llvm, --object and --stack-capacity require --backend llvm")
    if args.library and not (args.check or args.emit_c or args.inspect or args.emit_llvm or args.object):
        if native:
            parser.error("--library requires --check, --inspect, --emit-llvm or --object")
        parser.error("--library requires --check, --inspect or --emit-c")
    if (args.no_ir_pack or args.no_ir_eliminate) and not args.opt_ir:
        parser.error("--no-ir-pack and --no-ir-eliminate require --opt-ir")
    fusion = None
    if args.ir_fusion:
        if len(args.ir_fusion) != 1:
            parser.error("choose only one --ir-fusion mode")
        if not args.opt_ir or args.no_ir_eliminate:
            parser.error("--ir-fusion requires --opt-ir without --no-ir-eliminate")
        fusion = args.ir_fusion[0]
    if args.ir_split and fusion != "stream":
        parser.error("--ir-split requires --opt-ir --ir-fusion stream")
    if args.ir_count and (not args.opt_ir or args.no_ir_eliminate or fusion == "lookup"):
        parser.error("--ir-count requires --opt-ir with check elimination and excludes lookup")
    if args.ir_sum and (not args.opt_ir or args.no_ir_eliminate or fusion == "lookup"):
        parser.error("--ir-sum requires --opt-ir with check elimination and excludes lookup")
    reserve = None
    if args.ir_reserve:
        if len(args.ir_reserve) != 1:
            parser.error("choose only one --ir-reserve mode")
        if not args.opt_ir or args.no_ir_eliminate or fusion:
            parser.error("--ir-reserve requires --opt-ir with check elimination and separate loops")
        reserve = args.ir_reserve[0]
    try:
        source = args.source.read_text(encoding="utf8")
        if native:
            from llvm_backend01.backend import run
            if not args.check and (args.o or not (args.inspect or args.emit_llvm)):
                if (args.o or Path("a.out")).resolve() == args.source.resolve():
                    parser.error("would overwrite source")
            try:
                run(args, source)
            except ValueError as exc:
                print(f"{args.source}: {exc}", file=sys.stderr)
                return 1
            return 0
        if args.opt_ir:
            from ir01 import optimize, report
            comp, graphs = optimize(
                source, compact=not args.no_compact, library=args.library,
                pack=not args.no_ir_pack, eliminate=not args.no_ir_eliminate,
                fuse_lookup=fusion == "lookup", stream=fusion == "stream",
                project=fusion == "project", split_frame=args.ir_split,
                prove_count=args.ir_count, prove_sum=args.ir_sum, reserve=reserve,
            )
        else:
            comp = Compiler(source, args.opt_ranges, compact=not args.no_compact)
        code = comp.build(args.library)
        if args.check:
            return 0
        out = args.o
        if out and out.resolve() == args.source.resolve():
            parser.error("would overwrite source")
        if args.inspect or args.emit_c:
            if args.inspect and args.opt_ir:
                for name, result in comp.trace.items():
                    comp.info[name]["ir"] = report(result, graphs[name], fusion)
            text = json.dumps(comp.info, indent=2) + "\n" if args.inspect else code
            if out:
                out.write_text(text, encoding="utf8")
            else:
                sys.stdout.write(text)
        else:
            out = out or Path("a.out")
            if out.resolve() == args.source.resolve():
                parser.error("would overwrite source")
            subprocess.run(
                ["cc", "-std=c11", "-O2", "-x", "c", "-", "-o", str(out)],
                input=code,
                text=True,
                check=True,
            )
    except (
        Error,
        subprocess.CalledProcessError,
        OSError,
        UnicodeError,
        RecursionError,
    ) as e:
        print(f"{args.source}: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
