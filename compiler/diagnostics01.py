"""Shared syntax walks, liveness and borrow witnesses computed on rejection."""

from syntax01 import Node


def nodes(root, *, include_callees=False):
    """Preorder traversal. Skip direct callee names for read and liveness queries."""
    stack = [root]
    while stack:
        item = stack.pop()
        if isinstance(item, Node):
            yield item
            if not include_callees and item.op == "call" and item.args[0].op == "id":
                stack.append(item.args[1])
            else:
                stack.append(item.args)
        elif isinstance(item, (list, tuple)):
            stack.extend(reversed(item))


def all_nodes(x):
    return nodes(x, include_callees=True)


def is_conjunction(x):
    return x is not None and x.op == "binary" and x.args[0] == "&&"


def conjuncts(root, *, joins=False):
    """Terms in evaluation order. Optionally emit each && after its operands."""
    stack = [(root, False)]
    while stack:
        x, done = stack.pop()
        if not done and is_conjunction(x):
            if joins:
                stack.append((x, True))
            stack.append((x.args[2], False))
            stack.append((x.args[1], False))
        else:
            yield x


def live_before(statement, after, jumps):
    """Names that may be read by this statement or one of its continuations."""
    op = statement.op
    if op in jumps:
        return jumps[op]
    if op == "if":
        condition, yes, no = statement.args
        live = {n.args[0] for n in nodes(condition) if n.op == "id"}
        for branch in (yes, no):
            future = after
            for child in reversed(branch):
                future = live_before(child, future, jumps)
            live.update(future)
        return live
    # A nested loop handles its own jumps. Before entering it conservatively
    # include all its reads and the code after the loop, even if it runs forever.
    reads = {n.args[0] for n in nodes(statement) if n.op == "id"}
    return reads if op == "return" else after | reads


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
    # Ask the same transfer function which continuations a suffix can reach.
    # These three markers can never collide with source identifiers.
    fall, leave, repeat = object(), object(), object()
    targets = {"break": {leave}, "continue": {repeat}}
    paths = {fall}
    for level, (block, index) in enumerate(path):
        stmt = block[index]
        # An enclosing if contributes its continuation, never its other arm.
        # A loop can keep a name live even if it is only read at the top.
        if level and stmt.op in ("while", "loop"):
            if not back_edge and (fall in paths or repeat in paths):
                back_edge = use(stmt, "loop_use")
            # A break skips the rest of the body. With another iteration the
            # loop may eventually exit as well. A return has no continuation.
            paths = {fall} if paths else set()
        if not witness and fall in paths:
            tail = block[index + 1 :]
            witness = use(tail, "use")
            if not witness:
                reached = {fall}
                for child in reversed(tail):
                    reached = live_before(child, reached, targets)
                paths = (paths - {fall}) | (reached & {fall, leave, repeat})
        for prior in reversed(block[:index]):
            if prior.op in ("let", "var") and prior.args[0] == name:
                init = prior.args[2]
                direct = init.op == "unary" and init.args[0] in ("&", "&mut ")
                origin = site("borrow" if direct else "binding", init)
                # Do not follow the continuation past the binding's scope.
                witness = witness or back_edge
                return (origin, witness) if witness else (origin,)
    return ()
