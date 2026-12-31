"""Count source length, not an estimate of agent labour."""
import tiktoken
from exercise import ROOT, LAB, source


if __name__ == "__main__":
    codec = tiktoken.get_encoding("o200k_base")
    for name, raw in [("flat", source(LAB/"example")), ("nested", source(ROOT)),
                      ("check", (ROOT/"nested.nova").read_bytes()),
                      ("build", (ROOT/"build.sh").read_bytes())]:
        print(name, len(raw), len(codec.encode(raw.decode())))
