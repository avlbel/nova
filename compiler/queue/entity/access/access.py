"""Fixed-source experiment, not a pass for arbitrary Nova programs."""
import hashlib
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1]), str(HERE.parents[2])]
from proto import lower
from nova01 import Compiler

# Match only the two reviewed programs and the optional-read rewrites.
# Each binding snapshots its fields before any write to the store.
EXPECTED = {'bind1.nova': '26b29f9bb9b0b144dd32f5ccdf050aa0edec21d5720531070635fdc030fbce94', 'bind2.nova': '0ec533874d2246140d1b78383b56514b84658935dc40aa7fd5cb2dcf2ef1aef5', 'optional1.nova': '0062aa4152639edeafd78566c2557b78fdca11d3ffe783f9896f7259ac409f59', 'optional2.nova': '3b677f1d8224d45000c74e0ef48d756ed0ecea9920ad3a8df12325940714f400'}

def expand(text):
    def bind(m):
        indent, start, var, h, rest = m.groups()
        return (f"{indent}{start}jobs.has({h}){rest} {{\n"
                f"{indent}    let {var} = jobs.read({h})")
    text, n = re.subn(
        r"^( +)((?:if|while) (?:op != 0 && )?)let (\w+) = jobs\[(\w+)\]( && scanning == 1|) \{",
        bind, text, flags=re.M)
    if n != 2:
        raise ValueError("unexpected binding")
    text = re.sub(r"result = jobs\[(\w+)\]\?\.id \?\? 0", r"result = optId(\1)", text)
    src = lower(text, "pool")
    if "optId(" in src:
        src = re.sub(r"optId\((\w+)\)", r"zzOpt(\1, &zzPool)", src)
        src += """
fn zzOpt(h: Link<Job>, p: &Pool<Job>) -> usize {
    if p.has(h) {
        let v = p.get(h)
        return v.id
    }
    return 0
}
"""
    return src


def emit(t, mode):
    if mode == "plain":
        path = HERE.parents[1] / "solutions" / f"nova{t}" / "queue.nova"
        return Compiler(path.read_text(), True).build(True)
    if mode in ("old", "inline", "allinline"):
        src = lower((HERE.parent/f"trial{t}/queue.nova").read_text(), "pool")
        c = Compiler(src, True).build(True)
        if mode == "old":
            return c
        pattern = r"^([a-zA-Z_0-9]+ fn_zz\w+\()" if mode == "allinline" else r"^(S_Job fn_zzRead\()"
        return re.sub(pattern, r"static inline __attribute__((always_inline)) \1", c, flags=re.M)
    path = HERE / (("optional" if mode == "opt" else "bind") + str(t) + ".nova")
    c = Compiler(expand(path.read_text()), True).build(True)
    if hashlib.sha256(c.encode()).hexdigest() != EXPECTED.get(path.name):
        raise ValueError(f"{path.name}: generated code changed, review before specializing")
    if mode == "opt":
        c, n = re.subn(r"size_t fn_zzOpt\([^}]+?\{.*?\n\}\n(?=size_t fn_run)",
                      """static inline size_t fn_zzOpt(NLink h, Pool_0_Job *p) {
    return has_Pool_0_Job(p,h) ? p->data[h.slot].value.f_id : 0;
}
""", c, flags=re.S)
        if n != 1:
            raise ValueError("unexpected optional read")
    header, c = c.split("size_t fn_run(", 1)
    c = "size_t fn_run(" + c
    # Guard and read are separated only by pure conditions on scalars.
    # The guard is always evaluated before the read on the taken path.
    def replace(m):
        var, slot, pool, name = m.groups()
        data = f"{pool}->data[{slot}.slot].value"
        prefix = ""
        if mode == "twice":
            prefix = f'check(has_Pool_0_Job({pool},{slot}),"invalid link","read");\n'
        if mode in ("twice", "once"):
            return prefix + f"S_Job {name} = {data};"
        if mode not in ("fields", "opt"):
            raise ValueError(mode)
        fields = sorted(set(re.findall(r"\b" + name + r"\.f_(\w+)", c)))
        if not fields or not set(fields) <= {"id", "prev", "next", "dep"}:
            raise ValueError(fields)
        return "\n".join(f"{'size_t' if k=='id' else 'NLink'} {name}_f_{k} = {data}.f_{k};"
                         for k in fields)

    # Inline the first validity check in all three ablations.
    c, n = re.subn(r"S_Job (t\d+) = fn_zzRead\((t\d+),(t\d+)\);\nS_Job (v_\w+)=\1;",
                   replace, c)
    if n != 2:
        raise ValueError("unexpected snapshot count")
    for h in (("scan", "target") if t == 1 else ("at",)):
        c = re.sub(r"(NLink t\d+ = v_" + h + r";\nPool_0_Job \* t\d+ = &v_zzPool;\nbool t\d+ = )fn_zzHas",
                   r"\1has_Pool_0_Job_reversed", c, count=2 if h=="at" else 1)
    if c.count("has_Pool_0_Job_reversed") != 2:
        raise ValueError("unexpected guard count")
    c = c.replace("size_t fn_run(", """static inline bool has_Pool_0_Job_reversed(NLink h, Pool_0_Job *p) {
    return has_Pool_0_Job(p,h);
}
size_t fn_run(""")
    if mode in ("fields", "opt"):
        c = re.sub(r"\b(v_candidate|v_current|v_v|v_job)\.f_", r"\1_f_", c)
    return header + c
