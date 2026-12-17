"""Two trusted example libraries using the same format-independent demand API."""

from pathlib import Path

from demand01 import Provider, specialize
from nova01 import Compiler

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "flights"
CSV = (HERE.parents[1] / "examples/v01/csv.nova").read_text().split("fn main(")[0]
SCHEMA = (HERE / "schema.nova").read_text()
REPORT = "fn report(" + (OLD / "staged.nova").read_text().split("fn report(")[1]
APP = (HERE / "app.nova").read_text()
DECIMAL = (OLD / "query.nova").read_text().split("fn query(")[0]
POSITIONS = {
    "year": 1,
    "month": 2,
    "day": 3,
    "number": 11,
    "miles": 16,
    "hour": 17,
    "minute": 18,
}
REQUIRED = {"hour", "miles"}  # validated even when the caller ignores them
FLAGS = {"opt_ranges": True, "opt_scans": True, "fuse_loops": True}


def record(fields, get):
    # The only fallible validations are mandatory. The other numeric
    # conversions are total, with sentinel 100000 on malformed input.
    loads = [f"let {key} = {get(key)}" for key in POSITIONS if key in fields]
    init = ", ".join(f"{key}: {key if key in fields else '0'}" for key in POSITIONS)
    return "\n".join(
        loads
        + [
            "if hour > 23 || miles >= 100000 { return false }",
            "rows.push(Flight { " + init + " })",
        ]
    )


def fixed_reader(name, needed):
    fields = needed | REQUIRED
    body = record(
        fields,
        lambda key: f"column(text, start + {(1 + list(POSITIONS).index(key)) * 5})",
    )
    return f"""fn {name}(text: String, rows: &mut Array<Flight>) -> bool {{
    if text.byte_len % 40 != 0 {{ return false }}
    var start: usize = 0
    while start < text.byte_len {{
        let active = column(text, start)
        if active > 1 {{ return false }}
        if active == 1 {{
            {body}
        }}
        start = start + 40
    }}
    return true
}}
"""


def columns(needed):
    return sorted({4} | {POSITIONS[k] for k in needed | REQUIRED})


def csv_reader(name, needed):
    fields = needed | REQUIRED
    cols = columns(fields)
    # The generic reader keeps every field. The library chooses projection
    # only when some conversions can be skipped.
    if fields == POSITIONS.keys():
        if name != "readFlights":
            return None
        body = record(fields, lambda key: f"decimal(fields[start + {POSITIONS[key]}])")
        return f"""fn {name}(text: String, rows: &mut Array<Flight>) -> bool {{
    var fields = Array<String>()
    var ends = Array<usize>()
    if !parse_csv(text, &mut fields, &mut ends) {{ return false }}
    var i: usize = 0
    var start: usize = 0
    while i < ends.len {{
        if ends[i] != start + 20 {{ return false }}
        if fields[start + 4].byte_len != 0 {{
            {body}
        }}
        start = ends[i]
        i = i + 1
    }}
    return true
}}
"""
    # Keep both frames. Reuse the generic parser for quotes or unexpected
    # shapes. No result rows are emitted by the speculative scanner.
    width = len(cols)
    predicate = " || ".join(f"col == {col}" for col in cols)
    projected = record(
        fields, lambda key: f"decimal(fields[start + {cols.index(POSITIONS[key])}])"
    )
    full = record(
        set(POSITIONS), lambda key: f"decimal(fields[start + {POSITIONS[key]}])"
    )
    return f"""fn scan_{name}(text: String, fields: &mut Array<String>) -> bool {{
    let n = text.byte_len
    var i: usize = 0
    while i < n {{
        if fields.len >= {100000 * width} {{ return false }}
        var col: usize = 0
        loop {{
            let start = i
            while i < n {{
                let b = text.byte(i)
                if b == 44 || b == 10 || b == 13 {{ break }}
                if b == 34 {{ return false }}
                i = i + 1
            }}
            if {predicate} {{
                fields.push(text.slice_bytes(start, i))
            }}
            if i == n || text.byte(i) != 44 {{ break }}
            col = col + 1
            if col >= 20 {{ return false }}
            i = i + 1
        }}
        if col != 19 {{ return false }}
        if i < n {{
            let b = text.byte(i)
            i = i + 1
            if b == 13 && i < n && text.byte(i) == 10 {{ i = i + 1 }}
        }}
    }}
    return true
}}

fn {name}(text: String, rows: &mut Array<Flight>) -> bool {{
    if text.byte_len > 4194304 {{ return readFlights(text, &mut rows) }}
    var fields = Array<String>()
    var ends = Array<usize>()
    var start: usize = 0
    if scan_{name}(text, &mut fields) {{
        while start < fields.len {{
            if fields[start + {cols.index(4)}].byte_len != 0 {{
                {projected}
            }}
            start = start + {width}
        }}
    }} else {{
        if !parse_csv(text, &mut fields, &mut ends) {{ return false }}
        var i: usize = 0
        while i < ends.len {{
            if ends[i] != start + 20 {{ return false }}
            if fields[start + 4].byte_len != 0 {{
                {full}
            }}
            start = ends[i]
            i = i + 1
        }}
    }}
    return true
}}
"""


def program(fmt, app=APP):
    if fmt == "csv":
        library = CSV + DECIMAL
        emit = csv_reader
    elif fmt == "fixed":
        library = (HERE / "columns.nova").read_text()
        emit = fixed_reader
    else:
        raise ValueError(fmt)
    source = SCHEMA + library + emit("readFlights", frozenset(POSITIONS)) + REPORT + app
    return source, {"readFlights": Provider("Flight", emit)}


def compile_app(fmt, app=APP):
    source, providers = program(fmt, app)
    ordinary = Compiler(source, **FLAGS).build(library=True)
    compiler, trace = specialize(source, providers, **FLAGS)
    fast = compiler.build(library=True)
    # This prototype's row and byte budgets assume default stacks.
    # Honor any nonstandard runtime configuration with the original build.
    guarded = (
        "#if defined(NOVA_CAP) || defined(NOVA_STACK_BYTES)\n"
        + ordinary
        + "\n#else\n"
        + fast
        + "\n#endif\n"
    )
    return ordinary, guarded, trace
