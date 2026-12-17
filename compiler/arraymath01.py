"""Guard affine i32 fills and reverse sums so the C backend can vectorize."""

from arrays01 import length
from ranges01 import Unknown, binary, method, name, need, number


def index(x, counter):
    need(x.op == "index" and name(x.args[1]) == counter)
    return name(x.args[0])


def recognize(rows, pos, source):
    # arrays01 already proved the independent roots and exact push count.
    need(pos + 3 < len(rows))
    start, fill, end, reverse = rows[pos : pos + 4]
    need(end.op == "var" and reverse.op == "while")
    p, i = start.args[0], end.args[0]
    length(end.args[2], source)
    need(not any({p, i}.intersection(s.names()) for s in rows[pos + 4 :]))
    steps = fill.args[1]
    need(steps[0].op == "let" and index(steps[0].args[2], p) == source)
    x = steps[0].args[0]
    outputs = {}
    for step in steps[1:-1]:
        key, value = method(step, "push")
        need(value.op == "binary" and value.args[0] in ("+", "-"))
        op, lhs, rhs = value.args
        need(name(lhs) == x)
        delta = number(rhs)
        need(delta <= 2147483647)
        outputs[key] = delta if op == "+" else -delta
    need(outputs)
    cond, steps, other = reverse.args
    lhs, rhs = binary(cond, ">")
    need(name(lhs) == i and number(rhs) == 0 and not other and len(steps) == 2)
    dec, update = steps
    need(dec.op == "assign" and name(dec.args[0]) == i)
    lhs, rhs = binary(dec.args[1], "-")
    need(name(lhs) == i and number(rhs) == 1)
    need(update.op == "assign")
    total = name(update.args[0])
    expr = update.args[1]
    reads = []
    for _ in outputs:
        expr, term = binary(expr, "+")
        reads.append(index(term, i))
    need(name(expr) == total and set(reads) == outputs.keys())
    return total, outputs, reads[::-1]


def add(lhs, rhs):
    return f"({lhs} + {rhs})"


# Separate live root stacks and a borrowed input. GCC may otherwise
# version the loop for every pair of pointers, even with local restrict.
INDEPENDENT = """#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC ivdep
#endif"""


def emit(source, total, outputs, reads, original, mode):
    # The proof covers *every* original prefix, including the fill itself.
    # A speculative result is never published before this proof succeeds.
    width = len(outputs)
    peak = max(map(abs, outputs.values()))
    pointers, stores, lengths = [], [], []
    for key, delta in outputs.items():
        pointers.append(f"int32_t *restrict out_{key} = v_{key}.data;")
        if mode == "inline":
            # Use modulo 2^32 even on inputs which would trap. Copy bits so
            # out-of-range unsigned-to-signed casts are never required.
            stores.append(f"uint32_t bits_{key} = (uint32_t)in[j] + {delta % 2**32}u;")
            stores.append(f"memcpy(&out_{key}[j], &bits_{key}, sizeof(int32_t));")
        else:
            stores.append(f"out_{key}[j] = {add('in[j]', str(delta))};")
        lengths.append(f"v_{key}.len = count;")
    expr = "acc"
    for key in reads:
        expr = add(expr, f"out_{key}[j-1]")
    scan = """uint32_t mag = in[j]<0 ? 0u-(uint32_t)in[j] : (uint32_t)in[j];
    if (mag>peak) peak=mag;"""
    reverse = f"""for (size_t j=count; j>0; --j) {{
        acc = {expr};
    }}
    {chr(10).join(lengths)}
    v_{total}=acc;"""
    if mode == "fold":
        # No later read of these roots. Still open and reserve every stack.
        # Each input occurs once per output, with a known additive shift.
        shifts = sum(outputs.values()) % 2**32
        before = f"""uint32_t subtotal = 0;
for (size_t j=0; j<count; ++j) {{
    {scan}
    subtotal += (uint32_t)in[j];
}}"""
        success = f"""uint32_t bits = (uint32_t)acc + subtotal * {width}u + (uint32_t)count * {shifts}u;
    memcpy(&v_{total}, &bits, sizeof(int32_t));"""
    elif mode == "inline":
        # End the restrict scope before a replay via the original descriptors.
        # Descriptors still have length zero until the check commits.
        before = f"""{{
    {chr(10).join(pointers)}
{INDEPENDENT}
    for (size_t j=0; j<count; ++j) {{
        {scan}
        {chr(10).join(stores)}
    }}
}}"""
        success = chr(10).join(pointers) + "\n    " + reverse
    else:
        before = f"""for (size_t j=0; j<count; ++j) {{
    {scan}
}}"""
        success = f"""{chr(10).join(pointers)}
{INDEPENDENT}
    for (size_t j=0; j<count; ++j) {{
        {chr(10).join(stores)}
    }}
    {reverse}"""
    # NOVA_LIMIT is at most UINT32_MAX. Peak plus |delta| fits uint32_t,
    # even for INT32_MIN. Divide by the constant width before comparing.
    return f"""{{
size_t count = v_{source}->len;
const int32_t *in = v_{source}->data;
uint32_t peak = 0;
{before}
int32_t acc = v_{total};
uint32_t initial = acc<0 ? 0u-(uint32_t)acc : (uint32_t)acc;
if (initial <= INT32_MAX &&
    (uint64_t)count * (peak + {peak}u) <= (INT32_MAX - initial) / {width}u) {{
    {success}
}} else {{
{original}
}}
}}"""


def lower(lines, spans, source, fills, mode):
    replacements = []
    for rows, pos in fills:
        try:
            total, outputs, reads = recognize(rows, pos, source)
        except Unknown:
            continue
        begin = spans[id(rows[pos])][0]
        end = spans[id(rows[pos + 3])][1]
        selected = mode
        if mode == "fold" and any(
            outputs.keys() & set(s.names()) for s in rows[pos + 4 :]
        ):
            selected = "inline"
        code = emit(
            source, total, outputs, reads, "\n".join(lines[begin:end]), selected
        )
        replacements.append((begin, end, code, len(outputs)))
    for begin, end, code, _ in sorted(replacements, reverse=True):
        lines[begin:end] = [code]
    return [width for _, _, _, width in replacements]
