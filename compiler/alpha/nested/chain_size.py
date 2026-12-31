"""Count original and direct sources with the same decimal helper."""
from app import direct
from exercise import ROOT, LAB, source
import tiktoken

codec = tiktoken.get_encoding("o200k_base")
for name, text in [("A14", source(LAB/"example")), ("A15", source(ROOT)), ("A15.1", direct())]:
    print(name, len(text), len(codec.encode(text.decode())))
