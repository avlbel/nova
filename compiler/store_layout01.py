"""On-demand C11 Store storage facts. Never link or run the input program."""

from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from compiler01 import base, ctype, inner, plan_store


SELECTED = {
    "Index": "no_delete",
    "Dense": "dense_keys",
    "Local": "local_generation",
    "Birth": "id_generation",
    "Birth48": "packed_generation",
}


def run(args, text=None):
    try:
        return sp.run(
            args, input=text, capture_output=True, text=True, timeout=30, check=True
        ).stdout
    except sp.SubprocessError as exc:
        raise OSError(f"Store layout probe failed with {args[0]}") from exc


def sizes(code, types, cc="cc"):
    """Read symbol sizes of private probe arrays in a relocatable object."""
    target = run([cc, "-dumpmachine"]).strip()
    if not target:
        raise OSError("missing C target")
    probes = {f"nova_measure_{i}": t for i, t in enumerate(sorted(types))}
    unit = code + '\n#include <limits.h>\n_Static_assert(CHAR_BIT==8,"octets");\n'
    for name, t in probes.items():
        unit += f"unsigned char {name}[sizeof({t})];\n"
    with TemporaryDirectory() as work:
        obj = str(Path(work) / "layout.o")
        run([cc, "-std=c11", "-c", "-x", "c", "-", "-o", obj], unit)
        symbols = run(["nm", "-P", "-S", "-t", "d", "--defined-only", obj])
    result = {}
    for line in symbols.splitlines():
        fields = line.split()
        if not fields or fields[0] not in probes:
            continue
        t = probes[fields[0]]
        if (
            len(fields) != 4
            or fields[1] not in ("B", "C")
            or not fields[3].isdecimal()
            or int(fields[3]) == 0
            or t in result
        ):
            raise OSError("invalid Store size symbol")
        result[t] = int(fields[3])
    if result.keys() != types:
        raise OSError("missing Store size symbol")
    return target, result


def selection(comp, name):
    plan = comp._store_plan(name)
    if plan:
        return plan, {"code": SELECTED[plan.layout]}
    if not comp.compact:
        return None, {"code": "disabled"}
    # Replay only rejected plans, on the same checked AST. No separate set of
    # eligibility rules and no collection of evidence during ordinary builds.
    reason = {}
    _, params, ret, body = comp.fns[name]
    if plan_store(params, ret, body, comp.records, reason=reason) or not reason:
        raise OSError("inconsistent Store selection")
    return None, reason


def report(comp, code, cc="cc"):
    """Return one entry for each actual local Store opening in placement."""
    layouts = {}
    names = set()

    def representation(t, plan):
        link = plan.link if plan else "NLink"
        layout = plan.layout if plan else "Full"
        slot = "Slot_" + (layout + "_" if plan else "") + ctype(t)
        names.update((link, slot))
        return dict(layout=layout, link=link, slot=slot)

    for name, info in comp.info.items():
        stores = [x for x in info["placement"] if base(x["type"]) == "Store"]
        if not stores:
            continue
        plan, reason = selection(comp, name)
        guards = info.get("compact_store", {}).get("guards", [])
        entries = layouts[name] = []
        for site in stores:
            t = site["type"]
            if plan and inner(t) != plan.entity:
                raise OSError("inconsistent Store entity")
            entry = dict(
                site=site["site"],
                type=t,
                reason=reason,
                selected=representation(t, plan),
                guards=guards,
            )
            if guards:
                entry["fallback"] = representation(t, None)
            entries.append(entry)
    if names:
        target, measured = sizes(code, names, cc)
        for entries in layouts.values():
            for entry in entries:
                entry["target"] = target
                for field in ("selected", "fallback"):
                    if field in entry:
                        rep = entry[field]
                        rep["link_bytes"] = measured[rep["link"]]
                        rep["slot_bytes"] = measured[rep["slot"]]
    return layouts
