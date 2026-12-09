"""Insert a named print statement on the incoming control paths of one node."""
from dataclasses import dataclass
import json
import re

from novac import CONTROLLED, OPS, checked_functions, node_id, require
from nova_text import parse_graph


@dataclass(frozen=True)
class PrintInsertion:
    scope: str
    target: str
    name: str
    text: str

    def update(self, graph):
        require(self.scope in graph["functions"], f"unknown function {self.scope}")
        function = graph["functions"][self.scope]
        nodes = function["nodes"]
        site = f"{self.scope}/{self.target}"
        require(self.target in nodes, f"{site}: unknown node")
        require(nodes[self.target]["op"] in CONTROLLED, f"{site}: target must accept control")
        require(node_id(self.name) and self.name != self.target, "expected a distinct @name for the new node")
        new_node = {"op": "console.print_line", "inputs": {"text": {"text": self.text}},
                    "control": {"out": {"next": self.target}}}
        incoming = []
        if function["entry"] == self.target:
            incoming.append((function, "entry"))
        for node in nodes.values():
            edges = (node.get("control") or {}).get("out", {})
            incoming.extend((edges, port) for port, dest in edges.items() if dest == self.target)
        if self.name in nodes:
            existing = nodes[self.name]
            require(existing == new_node and len(incoming) == 1, f"{self.scope}/{self.name}: node ID already in use")
            return False
        for edges, port in incoming:
            edges[port] = self.name
        nodes[self.name] = new_node
        checked_functions(graph)
        return True

    def source_text(self, source, anchor, expected):
        pos = anchor.start
        start = max(source.rfind("\n", 0, pos), source.rfind("\r", 0, pos)) + 1
        prefix = source[start:pos]
        indent = re.match(r"[ \t]*", prefix).group()
        if prefix == indent and anchor.text != "}":
            # Keep immediately preceding, aligned comments with the old statement.
            while start:
                end = start - (2 if source.endswith("\r\n", 0, start) else 1)
                previous = max(source.rfind("\n", 0, end), source.rfind("\r", 0, end)) + 1
                if not source[previous:end].startswith(indent + "//"):
                    break
                start, pos = previous, previous + len(indent)
        # Prefer the target line's ending, including in a file with mixed endings.
        newline = re.search(r"\r\n|\r|\n", source[pos:]) or re.search(r"\r\n|\r|\n", source[max(0, start-2):start])
        eol = newline.group() if newline else "\n"
        statement = f"{self.name}: console.print_line({json.dumps(self.text, ensure_ascii=False)})"
        if anchor.text == "}" or prefix != indent:
            # An implicit return sits at the closing brace. An inline statement
            # shares a line with its opening brace. Infer indentation for the new line.
            local = re.findall(r"(?:\A|[\r\n])([ \t]+)(?=\S)", source[:pos])
            deeper = min((s for s in reversed(local) if s.startswith(indent) and s != indent),
                         key=len, default=None)
            unit = "\t" if "\t" in indent or local and "\t" in local[-1] else "    "
            body_indent = deeper or indent + unit
            if anchor.text == "}" and prefix == indent:
                insertion = body_indent[len(indent):] + statement + eol + indent
            elif anchor.text == "}":
                insertion = eol + body_indent + statement + eol + indent
            else:
                insertion = statement + eol + body_indent
        else:
            insertion = statement + eol + indent
        candidate = source[:pos] + insertion + source[pos:]
        rebuilt, _ = parse_graph(candidate, OPS)
        require(rebuilt == expected,
                f"{self.scope}/{self.target}: insertion here would also change another control path "
                "or the order of operations in the statement")
        return candidate


def added_print(original, revised):
    added = [(scope, nid, node) for scope, fn in revised["functions"].items()
             for nid, node in fn["nodes"].items()
             if nid not in original["functions"].get(scope, {}).get("nodes", {})]
    if not added:
        return None
    require(len(added) == 1, "apply supports one inserted print node at a time")
    scope, nid, node = added[0]
    require(node["op"] == "console.print_line" and "text" in node["inputs"]["text"],
            "apply supports inserting console.print_line with a text literal")
    return PrintInsertion(scope, node["control"]["out"]["next"], nid, node["inputs"]["text"]["text"])
