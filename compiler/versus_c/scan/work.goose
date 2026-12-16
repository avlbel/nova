fn space(x: u8) -> bool {
    return x == 32 || x == 9 || x == 10 || x == 13;
}

// JSON array of strings. Zero means invalid, otherwise count plus one.
fn strings(s: const u8[:]) -> i64 {
    let n = s.len;
    var i: i64 = 0;
    var result: i64 = 1;
    while i < n && space(s[i]) { i = i + 1; }
    if i == n || s[i] != 91 { return 0; }
    i = i + 1;
    while true {
        while i < n && space(s[i]) { i = i + 1; }
        if i == n { return 0; }
        if result == 1 && s[i] == 93 { break; }
        if s[i] != 34 { return 0; }
        i = i + 1;
        while true {
            while i < n {
                let b = s[i];
                if b == 34 || b == 92 || b < 32 { break; }
                i = i + 1;
            }
            if i == n || s[i] < 32 { return 0; }
            let ch = s[i];
            i = i + 1;
            if ch == 34 { break; }
            if i == n { return 0; }
            let e = s[i];
            i = i + 1;
            if e == 117 {
                var j: i64 = 0;
                while j < 4 {
                    if i == n { return 0; }
                    let h = s[i];
                    if !(h >= 48 && h <= 57 || h >= 65 && h <= 70 || h >= 97 && h <= 102) { return 0; }
                    j = j + 1;
                    i = i + 1;
                }
            } else {
                if e != 34 && e != 92 && e != 47 && e != 98 && e != 102 && e != 110 && e != 114 && e != 116 { return 0; }
            }
        }
        result = result + 1;
        while i < n && space(s[i]) { i = i + 1; }
        if i == n { return 0; }
        if s[i] == 93 { break; }
        if s[i] != 44 { return 0; }
        i = i + 1;
    }
    i = i + 1;
    while i < n && space(s[i]) { i = i + 1; }
    if i == n { return result; }
    return 0;
}

// Count records starting with "ERR ".
fn logs(s: const u8[:]) -> i64 {
    let n = s.len;
    var i: i64 = 0;
    var count: i64 = 0;
    while i < n {
        if n - i >= 4 && s[i] == 69 && s[i + 1] == 82 && s[i + 2] == 82 && s[i + 3] == 32 {
            count = count + 1;
        }
        while i < n && s[i] != 10 { i = i + 1; }
        if i < n { i = i + 1; }
    }
    return count;
}

// Count all occurrences of "ERR " in the byte stream.
fn matches(s: const u8[:]) -> i64 {
    let n = s.len;
    var i: i64 = 0;
    var count: i64 = 0;
    while i < n {
        while i < n && s[i] != 69 { i = i + 1; }
        if n - i < 4 { break; }
        if s[i + 1] == 82 && s[i + 2] == 82 && s[i + 3] == 32 {
            count = count + 1;
        }
        i = i + 1;
    }
    return count;
}

fn scalars(s: const u8[:]) -> i64 {
    var count: i64 = 0;
    var i: i64 = 0;
    while i < s.len {
        if s[i] < 128 || s[i] >= 192 { count = count + 1; }
        i = i + 1;
    }
    return count;
}

export fn keepnums(xs: const i32[:], dst: i32[:]) -> i64 {
    var used: i64 = 0;
    var i: i64 = 0;
    while i < xs.len {
        let v = xs[i];
        if v >= 0 {
            dst[used] = v;
            used = used + 1;
        }
        i = i + 1;
    }
    return used;
}

export fn runtext(op: i64, s: const u8[:]) -> i64 {
    if op == 0 { return strings(s); }
    if op == 1 { return logs(s); }
    if op == 2 { return matches(s); }
    return scalars(s);
}

fn main() {}
