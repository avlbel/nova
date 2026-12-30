"""Private state passing for one checked C11 loop. No public ABI changes."""
from copy import copy
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "targeted"))
from targeted import choose as targeted
from carry_calls import CALL, FORCE, closed, owners, roots
from compiler01 import Compiler, Error, ctype
from diagnostics01 import nodes
from slot_update import SCALAR, Skip, Slot, require

LEVELS = {"carry": 0, "carry_root": 1}
ARMS = ("stock", "targeted", *LEVELS)


class Private(Slot):
    """Reuse the checked scalar lowering and the active-name discipline of slot."""
    def __init__(self, c, key):
        super().__init__(c, key)
        self.fields = 0

    def plain_read(self, arg):
        if arg.op != "field" or not self.is_active(arg.args[0]):
            return False
        return self.comp.records[self.record].get(arg.args[1]) in SCALAR

    def transfer(self, x, pointer="slot"):
        if not self.is_active(x):
            name, source, others, types, _ = self.signature(x, True)
            if not self.is_active(source) and others and all(map(self.plain_read, others)):
                # Every late operand is a total read of this private flat value.
                # Capture these scalars before the nested update overwrites them.
                rest = self.scalar_args(others, types)
                self.fields += len(rest)
                self.transfer(source, pointer)
                self.emit(f"slot_{name}(" + ",".join([pointer, *rest]) + ");")
                return
        # The inherited path updates a separate copy before evaluating a
        # potentially trapping late argument. It still sees the old record.
        super().transfer(x, pointer)

    def definition(self, force):
        require(self.lower(self.body))
        prefix = FORCE if force else "static "
        result = "void" if self.update else ctype(self.result)
        qualifier = "" if self.update else "const "
        first = f"{qualifier}{ctype(self.record)} *slot"
        rest = "".join(f", {ctype(t)} v_{k}" for k, t in list(self.params.items())[1:])
        signature = f"{prefix}{result} slot_{self.function_name}({first}{rest})"
        return signature + " {\n" + "\n".join(self.lines) + "\n}\n"


def owner_args(c, owner, key):
    """Only direct local x = F(x, ...) with already computed scalar identifiers."""
    _, _, _, body = c.fns[owner]
    items = list(nodes(body))
    require(sum(s.op in ("while", "loop") for s in items) == 1)
    require(not any(s.op == "unary" and s.args[0].startswith("&") for s in items))
    require(CALL.findall(c.done[owner]).count(key) == 1)
    sites = [s.args[1] for s in items if s.op == "call" and
             s.args[0].op == "id" and s.args[0].args[0] == key]
    require(len(sites) == 1 and all(arg.op == "id" for arg in sites[0]))
    args = [arg.args[0] for arg in sites[0]]
    # Require the declaration to dominate the loop. A later binding with
    # the same spelling could describe a different object.
    loops = [i for i, s in enumerate(body) if s.op in ("while", "loop")]
    require(len(loops) == 1)
    require(any(s.op == "var" and s.args[0] == args[0] for s in body[:loops[0]]))
    return args


def lower_owner(c, owner, key, args):
    """Validate the entire copy/call/assign window emitted by the ordinary producer."""
    _, params, result, _ = c.fns[key]
    body = c.done[owner]
    lines = body.split("\n")
    i, = (i for i, line in enumerate(lines) if key in CALL.findall(line))
    start = i - len(args)
    require(start >= 0 and i + 1 < len(lines))
    shape = rf"{ctype(result)} (t[0-9]+) = fn_{key}\((t[0-9]+(?:,t[0-9]+)*)\);"
    match = re.fullmatch(shape, lines[i])
    require(match)
    temps = match[2].split(",")
    require(len(temps) == len(args) == len(params))
    require(len(set([match[1], *temps])) == len(temps) + 1)
    expected = [f"{ctype(t)} {tmp} = v_{arg};"
                for t, tmp, arg in zip(params.values(), temps, args)]
    require(lines[start:i] == expected and lines[i+1] == f"v_{args[0]}={match[1]};")
    # Both temporaries must be dead outside this exact copy/call/store.
    # Generated identifiers contain only ASCII letters, digits and underscores.
    removed = {temps[0], match[1]}
    outside = "\n".join(lines[:start] + lines[i+2:])
    require(removed.isdisjoint(re.findall(r"\bt[0-9]+\b", outside, re.ASCII)))
    actuals = ",".join(["&v_" + args[0], *temps[1:]])
    call = f"slot_{key}({actuals});"
    return "\n".join(lines[:start] + lines[start+1:i] + [call] + lines[i+2:])


def choose(c, code, owner, *, levels=0, limit=8192, depth=16, budget=32768,
           snapshot_words=2048, private=Private):
    """Choose one closed transition or return the entire original library unchanged."""
    try:
        require(levels in (0, 1) and owner in c.done and c.opt_ranges)
        require(not (c.static_lanes or c.loop_ir or c.array_layout or c.opt_scans))
        require(not c._proved_scalar_arithmetic and not c.info[owner]["unknown_effects"])
        require(not c.info[owner].get("range_guards") and "slot_" not in code)
        require(not set(c.info[owner]).intersection({"compact_store", "text_writer", "byte_scans"}))
        bodies = "".join(c.done.values())
        require(code.endswith(bodies))
        known = closed(c, limit, depth)
        sites = dict(owners(c, set(c.done))).get(owner, set())
        require(len(sites) == 1 and sites <= set(roots(c, known)))
        key, = sites
        args = owner_args(c, owner, key)
        mark = {key}
        for k in reversed(known):
            if k in mark:
                mark.update(known[k].children)

        # The private lowering owns its temporary counter and signature table.
        # The already checked functions and record declarations are read-only.
        local = copy(c)
        local.slots = {}
        definitions = []
        spent = fields = copies = 0
        for k in known:
            if k not in mark:
                continue
            proc = private(local, k)
            require(proc.record == c.fns[key][2])
            layout = c.records[proc.record]
            require(set(layout.values()) <= SCALAR)
            body = proc.definition(force=levels == 1 and k == key)
            # Charge all declared snapshots, including mutually exclusive paths.
            # This is a source budget, not an estimate of the final machine stack.
            snapshot_words -= proc.saves * len(layout) + proc.fields
            require(snapshot_words >= 0)
            spent += body.count("\n")
            require(spent <= budget)
            fields += proc.fields
            copies += proc.saves
            local.slots[k] = proc.record, proc.update
            definitions.append(body)
        replacement = lower_owner(c, owner, key, args)
        public = "".join(replacement if k == owner else b for k, b in c.done.items())
        stats = dict(levels=levels, definitions=len(mark), lines=spent, fields=fields,
                     copies=copies, expanded=known[key].cost, depth=known[key].depth)
        return code[:-len(bodies)] + "".join(definitions) + public, {owner: {key: stats}}
    except (Skip, Error, RecursionError):
        return code, {}


def emit(text, owner, **options):
    c = Compiler(text, opt_ranges=True)
    return choose(c, c.build(library=True), owner, **options)


def units(text, task):
    """Fixture-specific controls for the four complete Wallet translation units."""
    from native_loop import wrapper
    c = Compiler(text, opt_ranges=True)
    stock = c.build(library=True)
    full, plan = targeted(c, stock, task)
    assert set(plan) == {task} and set(plan[task]) == {"apply_event"}
    code = {"stock": stock, "targeted": full}
    for arm, level in LEVELS.items():
        code[arm], picks = choose(c, stock, task, levels=level)
        assert set(picks) == {task} and picks[task]["apply_event"]["levels"] == level
    bridge = "\n" + wrapper(task, True)
    exports = {"trial"} | {"fn_" + k for k in c.done}
    return {k: (v + bridge).encode() for k, v in code.items()}, exports
