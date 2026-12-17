export fn compute(op: i64, xs: const i32[:]) -> i64 {
    var r: i64 = 0;
    var i: i64 = 0;
    var found = false;
    var bad = false;
    if op <= 3 {
        var d: i64 = 21;
        if op == 0 { d = 0; }
        if op == 1 { d = 7; }
        while i < xs.len {
            let x: i64 = xs[i];
            var term: i64 = 0;
            if x >= 0 { term = x + d; }
            r += term;
            i += 1;
        }
    }
    if op == 4 || op == 5 {
        while i < xs.len {
            let x: i64 = xs[i];
            if x > 2147483640 { bad = true; }
            var term: i64 = 0;
            if x >= -7 && x < 193 {
                term = 1;
                if op == 4 { term = x + 14; }
            }
            r += term;
            i += 1;
        }
    }
    if op == 6 {
        while i < xs.len {
            let x: i64 = xs[i];
            if x > 2147483640 { bad = true; }
            if x >= 0 && x < 193 && x + 7 > r { r = x + 7; }
            i += 1;
        }
    }
    if op == 7 {
        while i < xs.len {
            let x: i64 = xs[i];
            if x + 7 < r { r = x + 7; }
            i += 1;
        }
    }
    if op == 8 {
        while i < xs.len {
            let x: i64 = xs[i];
            if x > 2147483640 { bad = true; }
            if x == 10 { found = true; }
            if !found && x >= -7 { r += 1; }
            i += 1;
        }
    }
    if op == 9 {
        while i < xs.len {
            let x: i64 = xs[i];
            var term: i64 = 0;
            if x < 200 { term = x + 7; }
            r += term;
            if r < -2147483648 || r > 2147483647 { return -2147483649; }
            i += 1;
        }
    }
    if bad || r > 2147483647 { return -2147483649; }
    return r;
}
fn main() {}
