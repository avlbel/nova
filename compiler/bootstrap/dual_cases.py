"""Assignment probes for the installed checker. No compiler rewrites."""
from itertools import product

import loan_mixed
import loan_order_oracle as m


M = 'fn t(a:&mut Array<usize>,v:usize)->usize{return v}\n'
F = 'fn f(x:&mut Array<usize>){\n'
L = 't(&mut x,0)'
R = 't(&mut x,x.len)'
B = f'x[{L}]={R}'
TERMS = ('0', L, R, 'false', 'missing()', 'gone')
COUNTERS = ('x[missing()]', 'x[absent]', 'x[false]', 'x[1]', 'x.len',
            'x.remove(0)', 'x.remove(missing())', 'x.remove(false)',
            'x.len+missing()', 'missing()+x.len', 'absent+x.len',
            'false+x.len', 'x.len+absent', 'x.len+false', 't(&mut x,missing())')


def ordered(case, body, header=F, method=M, tails=''):
    return case, (method + header + body + '\n}\n' + tails).encode()


def edges():
    yield ordered("good_first", B)
    yield ordered("good_late", B, F, "", M)
    yield ordered("bad_first", B, F, M.replace("return v", "return false"))
    yield ordered("bad_late", B, F, "", M.replace("return v", "return false"))
    yield ordered("unknown_late", B, F, "", M.replace("return v", "return absent()"))
    via = M.replace("return v", "return z()")
    invalid = "fn z()->usize{return false}\n"
    yield ordered("dependent_late", B, F, via, invalid)
    yield ordered("dependent_after", B, F, "", via + invalid)
    yield ordered("root_miss", f'missing[false]={R}')
    yield ordered("field_miss", f'x[false].missing={R}')
    yield ordered("var_miss", 'x[false]=missing')
    yield ordered("call_miss", 'x[false]=missing()')
    yield ordered("binding", "x=x")
    yield ordered("binding_bad", "x=missing()")
    yield ordered("immutable", f'x[false]={R}', F.replace("mut ", ""))
    yield ordered("readonly", f'x[0]={R}', F.replace("mut ", ""))
    yield ordered("pure_index", f'x[0]={R}')
    yield ordered("nested1", f'x[false]=x.remove({R})')
    yield ordered("nested2", 'x[false]=t(&mut x,x.remove(0))')
    yield ordered("nested3", 'x[false]=t(&mut x,x[0])')
    yield ordered("nested4", 'x[false]=t(&mut x,x[missing()])')
    for i, leaf in enumerate(('missing()', 'absent', 'false', '1')):
        pair = [f'{R}+{leaf}', f'{leaf}+{R}']
        if i == 1:
            pair.reverse()
        for j, rhs in enumerate(pair):
            yield ordered(f"sum{2*i+j+1}", 'x[false]=' + rhs)
    yield ordered("sc", f'x[false]=false && ({R}==0)')
    yield ordered("too_long_right", f'x[first]={R}' + '+0'*130)
    yield ordered("too_long_left", f'x[{L}' + '+0'*130 + f']={R}')
    yield ordered("if_only", f'if false {{ x[false]={R} }}')
    yield ordered("first_fail", f'x[false]=0\nx[false]={R}')
    yield ordered("stray_form", f'x[false]={R}\nlet v = none')


def forms():
    """Model the two subexpressions separately before consulting either compiler."""
    x, y, z, c = m.X, m.Y, m.Z, m.ITEMS
    call, index, length = m.call, m.index, m.length
    args = [m.Piece('0'), length(x), call(x, True), call(y, True), call(y, True, length(y, 1)),
            call(x, True, index(x, '0')), call(y, True, call(y, True)), call(x, False, call(x, True))]
    rhs = [*args, call(x, True, length(x)), call(x, True, length(x, 2)),
           call(x, True, index(x, length(x))), call(y, True, index(y, '0', 1)),
           call(y, True, index(y, length(y), 1)), call(z, True, length(z)),
           call(z, True, call(z, False)), call(x, True, length(z)),
           call(c, True, index(c, '0', field=1)), call(c, True, length(c))]
    for dest, part, source in product((x, y, c), args, rhs):
        lhs = index(dest, part)
        expr = m.join(lhs, "=", source)
        unit = m.program(m.join(expr, m.END))
        eq = unit.text.index('=', unit.text.index("fn probe"))
        errs = [e for e, _ in m.conflicts(unit)]
        left = next((e for e in errs if e < eq), None)
        right = next((e for e in errs if e > eq), None)
        b4, py = left or right, right or left
        split = 'both' if right and left else 'L' if left else 'R' if right else 'ok'
        verdict = m.message(unit.text, b4) or b'0\n'
        expected = ("E_BORROW", m.position(unit.text, py)) if py else ("ok", None)
        yield expr.text, unit.text.encode(), (split, verdict, expected)


def limits():
    bad = m.call(m.Y, True, m.length(m.Y))
    good = m.Piece('0')
    for side, n, other in product(('lhs', 'rhs'), (255, 256, 257), (True, False)):
        # Base and index add two nodes. Parentheses are not nodes.
        large = m.sized_call(n - (2 if side == 'lhs' else 0), m.X)
        a = large if side == 'lhs' else m.call(m.X, True) if other else good
        b = large if side == 'rhs' else bad if other else good
        stmt = m.join(m.index(m.X, a), '=', b, m.END)
        unit = m.program(stmt)
        yield f'{side}{n}-' + ('conflict' if other else 'ok'), unit.text.encode()
    for n in (131071, 131072, 131073):
        stmt = m.join(m.index(m.X, m.call(m.X, True)), '=', bad, m.END)
        yield f'bytes{n}', m.program(stmt, size=n).text.encode()


def cases():
    for group, body in loan_mixed.cases():
        if group == "assign":
            yield "old", body, (loan_mixed.PREFIX + body + "\r\n}").encode(), None
    for left, right in product(TERMS, repeat=2):
        body = f'x[{left}]={right}'
        yield "mini", *ordered(body, body), None
    for label, raw in edges():
        yield "edge", label, raw, None
    for inner, left in product(COUNTERS, ("0", L)):
        body = f'x[{left}]=t(&mut x,{inner})'
        yield "counter", *ordered(body, body), None
    for item in forms():
        yield "cross", *item
    for label, raw in limits():
        yield "limits", label, raw, None
