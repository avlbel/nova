"""Combine existing Nova sources. Only the two parsers opt into trusted mode."""

from pathlib import Path

from native01 import specialize_native
from nova01 import Compiler

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OLD = HERE.parents[1] / "flights"
APP = (HERE.parent / "app.nova").read_text()
FLAGS = {"opt_ranges": True, "opt_scans": True, "fuse_loops": True}


def source(fmt, app=APP):
    if fmt == "csv":
        helpers = (ROOT / "examples/v01/csv.nova").read_text().split("fn main(")[0]
        helpers += (OLD / "query.nova").read_text().split("fn query(")[0]
    elif fmt == "fixed":
        helpers = (HERE.parent / "columns.nova").read_text()
    else:
        raise ValueError(fmt)
    report = "fn report(" + (OLD / "staged.nova").read_text().split("fn report(")[1]
    return (
        (HERE.parent / "schema.nova").read_text()
        + helpers
        + (HERE / "reader.nova").read_text()
        + (HERE / (fmt + ".nova")).read_text()
        + report
        + app
    )


def compile_app(fmt, app=APP):
    src = source(fmt, app)
    full = Compiler(src, **FLAGS).build(library=True)
    compiler, trace = specialize_native(
        src, ["readFlights"], trusted=["readFlights"], **FLAGS
    )
    fast = compiler.build(library=True)
    guarded = (
        "#if defined(NOVA_CAP) || defined(NOVA_STACK_BYTES)\n"
        + full
        + "\n#else\n"
        + fast
        + "\n#endif\n"
    )
    return full, guarded, trace
