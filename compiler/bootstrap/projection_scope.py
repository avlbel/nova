"""Count sites, without assuming that a whole function can be checked."""

from collections import Counter

import bind_ref
import projection_check
import subset


def main():
    source = projection_check.program()
    subset.check(source)
    ref = bind_ref.Reference(source)
    functions = ref.tree.functions
    returns = Counter()
    direct = Counter()
    ids = Counter()
    fields = Counter()
    declared = {i + 1: r for i, r in ref.roles.items() if r in ("param", "decl")}

    def origin(node):
        k = ref.indices[node.pos]
        return declared.get(ref.targets[k], ref.roles[k])

    for _, args, _, body in functions.values():
        for node in subset.nodes(body):
            if node.op == "return":
                x = node.args[0]
                returns[x.op if x else "void"] += 1
                if x and x.op == "id":
                    direct[origin(x)] += 1
            if node.op == "id":
                ids[origin(node)] += 1
            if node.op == "field":
                root = node.args[0]
                if root.op != "id":
                    fields["indirect"] += 1
                elif origin(root) == "param" and args[root.args[0]] in ref.tree.records:
                    fields["record_parameter"] += 1
                else:
                    fields[origin(root)] += 1
    print(
        "functions",
        len(functions),
        "records",
        len(ref.tree.records),
        "tokens",
        len(ref.items),
    )
    print("return", sum(returns.values()), dict(returns))
    print("return_id", dict(direct))
    print("id", sum(ids.values()), dict(ids))
    print("field", sum(fields.values()), dict(fields))


if __name__ == "__main__":
    main()
