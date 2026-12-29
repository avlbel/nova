"""Generate the private 128-word input ABI and six output groups for Zed 0.9."""
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIELDS = ("cash 10000 spent credited refunded fees today daily days high low "
          "accepted errors streak longest last frozen closed held ticket issued remaining expirations").split()


def source(ttl, daily):
    params = ", ".join(f"x{i}: u64" for i in range(128))
    words = ", ".join(f"x{i}" for i in range(128))
    values = [f"word(s.{field})" if field != "10000" else field for field in FIELDS] + ["0"]
    outputs = []
    for i in range(0, 23, 4):
        args = ", ".join(values[i:i+4])
        outputs.append(f"n{i} = match outData(dst, {i}, {args}) {{ #lost -> @sentinel 0, x -> x, }};")
    code = (HERE / "wallet.zed").read_text()
    for before, after in (("PARAMETERS", params), ("WORDS", words), ("OUTPUTS","\n    ".join(outputs)),
                          ("TTL",str(ttl)), ("DAILY",str(daily))):
        assert code.count(before) == 1
        code = code.replace(before, after)
    return code


def adapter():
    code = (HERE / "wallet_adapter.c").read_text()
    assert code.count("ARGUMENTS") == 1
    return code.replace("ARGUMENTS", ", ".join(f"ops[{i}]" for i in range(128)))
