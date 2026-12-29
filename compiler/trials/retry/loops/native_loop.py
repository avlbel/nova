"""Supply a native loop in Nova or C. Adapters only pass inputs and write final fields."""
from array import array
from pathlib import Path
from random import Random
import sys

from wallet_lab import ARMS, native_sources, inputs
from carry_calls import emit
from forge import adapter
from truth import wallet
from vectors import read

HOME = Path(__file__).resolve().parent
TASKS = ("batch", "generate")
SEEDS = {"short": 29311, "wide": 29312}
MODULUS = 2147483647
ROWS = 4096
COUNT = 64
BATCH = """    Array_0_usize data = {.len=2*count, .data=(size_t *)ops};
    S_Wallet s = fn_batch(initial, count, &data);
"""
GEN_NOVA = """    size_t seed = count ? ops[0] : initial;
    S_Wallet s = fn_generate(seed, count);
"""
GEN_C = """    size_t r = count ? ops[0] : initial;
    Wallet s = start(r % 1001);
    for (size_t i = 0; i < count; ++i) {
        r = (r * 48271 + 1) % 2147483647;
        event(&s, r % 12, (r / 12) % 501);
    }
"""


def wrapper(task, nova):
    base = adapter("W", nova)
    if task == "batch" and not nova:
        return base
    launch = BATCH if task == "batch" else GEN_NOVA if nova else GEN_C
    return base[:base.index("\n")+1] + launch + base[base.index("    out[0]"):]


def module(task, raw):
    assert task in TASKS
    return raw.decode() + "\n" + (HOME / (task + ".nova")).read_text()


def source(task, files, block, variant):
    """Reuse the actual Wallet bytes captured in this block. Only Nova owners transform."""
    assert task in TASKS
    if variant in ("inplace", "value"):
        c = native_sources(block)[variant]
        return c.removesuffix(adapter("W")) + wrapper(task, False), {}
    assert variant in ("stock", "owner")
    mode = "base" if variant == "stock" else "owner"
    code, plan = emit(module(task, files[block]), mode=mode)
    if mode == "owner":
        assert set(plan) == {task, "simulate"}
        assert set(plan[task]) == {"apply_event"}
    if task == "batch":
        assert "Array_0_usize * v_events" in code
        fn = code.split("S_Wallet fn_batch(")[1]
        assert fn.count("index_of(") == 2 and "resize_frame(" not in fn
    return code + "\n" + wrapper(task, True), plan


def seeds(part):
    if part == "probe":
        return [(s,n) for s in (0,1,1000,1001,MODULUS-1)
                for n in range(65) if n or s < 1001]
    rng = Random(SEEDS[part])
    seq = [0, 1, MODULUS-1] + [rng.randrange(MODULUS) for _ in range(ROWS-3)]
    assert len(set(seq)) == ROWS
    return [(s,COUNT) for s in seq]


def steps(seed, count):
    for _ in range(count):
        seed = (48271*seed + 1) % MODULUS
        yield seed % 12, seed // 12 % 501


def generate(part, block):
    rows = seeds(part)
    data = array("Q", [len(rows), 0])
    assert data.itemsize == 8 and sys.byteorder == "little"
    reply = array("Q")
    for seed, count in rows:
        initial = seed % 1001
        data.extend([initial,count])
        if count:
            data.append(seed)
            data.extend([0]*(2*count-1))
        reply.extend(wallet(initial, steps(seed,count), block))
    data[1] = len(data)-2
    assert len(reply)==23*len(rows)
    return data.tobytes(), reply.tobytes()


def vector(task, folder, part, block):
    if task == "batch":
        path, reply = read(folder, "W", part, block)
        return path.read_bytes(), reply
    assert task == "generate"
    return generate(part, block)
