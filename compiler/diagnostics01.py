"""Shared borrow traversal. Source witnesses are computed only on rejection."""

from syntax01 import Node


def nodes(root):
    """Walk in source order without treating the name of a function as a read."""
    stack = [root]
    while stack:
        item = stack.pop()
        if isinstance(item, Node):
            yield item
            if item.op == "call" and item.args[0].op == "id":
                stack.append(item.args[1])
            else:
                stack.append(item.args)
        elif isinstance(item, (list, tuple)):
            stack.extend(reversed(item))


def context(body, pos):
    """Return enclosing statement lists, from the innermost out."""
    pending = [(body, ())]
    while pending:
        block, outer = pending.pop()
        for i, stmt in enumerate(block):
            if stmt.op in ("if", "while", "loop"):
                condition, yes, no = stmt.args
                if stmt.pos != pos and not any(x.pos == pos for x in nodes(condition)):
                    path = ((block, i), *outer)
                    pending.extend(((no, path), (yes, path)))
                    continue
            elif not any(x.pos == pos for x in nodes(stmt)):
                continue
            return ((block, i), *outer)
    return ()


def borrow_sites(body, pos, name):
    """Explain a conservative live name, not a dynamic path or a last use."""
    path = context(body, pos)
    if not path:
        return ()

    def site(role, node):
        return dict(role=role, pos=node.pos, name=name)

    def use(root, role):
        for node in nodes(root):
            # A suffix may contain its own, still unchecked, binding.
            if node.op in ("let", "var", "bind") and node.args[0] == name:
                return None
            if node.op == "id" and node.args[0] == name:
                return site(role, node)

    block, index = path[0]
    witness = use(block[index], "statement_use")
    back_edge = None
    for level, (block, index) in enumerate(path):
        stmt = block[index]
        # An enclosing if contributes its continuation, never its other arm.
        # A loop can keep a name live even if it is only read at the top.
        if level and stmt.op in ("while", "loop") and not back_edge:
            back_edge = use(stmt, "loop_use")
        if not witness:
            witness = use(block[index + 1 :], "use")
        for prior in reversed(block[:index]):
            if prior.op in ("let", "var") and prior.args[0] == name:
                init = prior.args[2]
                direct = init.op == "unary" and init.args[0] in ("&", "&mut ")
                origin = site("borrow" if direct else "binding", init)
                # Do not follow the continuation past the binding's scope.
                witness = witness or back_edge
                return (origin, witness) if witness else (origin,)
    return ()
