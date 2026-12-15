"""Generate paired syntax samples from the original agent solutions."""
from pathlib import Path
import re


for t in (1, 2):
    s = Path(f"../trial{t}/queue.nova").read_text()
    s = re.sub(r"while jobs.has\((\w+)\)(.*?) \{\n +let (\w+) = jobs.read\(\1\)",
               r"while let \3 = jobs[\1]\2 {", s)
    s = re.sub(r"if (.*?)jobs.has\((\w+)\) \{\n +let (\w+) = jobs.read\(\2\)",
               r"if \1let \3 = jobs[\2] {", s)
    if s.count("let ") < 2 or s.count("jobs[") != 2 or "jobs.read" in s:
        raise ValueError(t)
    Path(f"bind{t}.nova").write_text(s)
    # Separate read-only events from updates that use the neighbours.
    a = s.index("        if let job =" if t == 1 else "        if op != 0 && let v =")
    b = s.index("                if jobs.has(", a)
    v, h = ("job", "target") if t == 1 else ("v", "at")
    s = s[:a] + f"""        if op == 4 || op == 6 || op == 7 {{
            result = jobs[{h}]?.id ?? 0
        }}
        if op == 1 || op == 2 || op == 3 || op == 5 {{
            if let {v} = jobs[{h}] {{
                result = {v}.id
""" + s[b:]
    Path(f"optional{t}.nova").write_text(s)
