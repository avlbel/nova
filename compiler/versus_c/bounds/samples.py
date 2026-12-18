"""Independent controls. First copy all or only nonzero values, then count."""

def pair(filtered):
    push = "buf.push(xs[i])"
    if filtered:
        push = "if xs[i] != 0 { " + push + " }"
    return """fn count(xs: &Array<i32>) -> usize {
    var buf = Array<i32>()
    var i: usize = 0
    while i < xs.len {
        PUSH
        i = i + 1
    }
    var j: usize = 0
    var hits: usize = 0
    while j < buf.len {
        if buf[j] >= 0 { hits = hits + 1 }
        j = j + 1
    }
    return hits
}
""".replace("PUSH", push)
