export fn read_op(op: i64, xs: const i32[:]) -> i64 {
    var i: i64 = 0;
    var n: i64 = 0;
    if op == 0 {
        while i < xs.len && xs[i] != 17 { i += 1; }
        return i;
    }
    if op == 1 {
        while i < xs.len {
            if xs[i] >= 0 { n += 1; }
            i += 1;
        }
        return n;
    }
    var best: i32 = 0;
    while i < xs.len {
        if xs[i] > best { best = xs[i]; }
        i += 1;
    }
    return best;
}

export fn write_op(op: i64, xs: const i32[:], dst: i32[:]) -> i64 {
    var i: i64 = 0;
    var used: i64 = 0;
    if op == 2 {
        while i < xs.len {
            let v = xs[i];
            if v >= 0 {
                dst[used] = v;
                used += 1;
            }
            i += 1;
        }
        return used;
    }
    while i < xs.len {
        if xs[i] > 2147483640 { return -1; }
        dst[i] = xs[i] + 7;
        i += 1;
    }
    return i;
}

export fn text_op(op: i64, s: const u8[:]) -> i64 {
    var i: i64 = 0;
    if op == 5 {
        while i < s.len && s[i] != 10 { i += 1; }
        return i;
    }
    var n: i64 = 0;
    while i < s.len {
        if s[i] == 10 { n += 1; }
        i += 1;
    }
    return n;
}
fn main() {}
