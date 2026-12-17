export fn compute(xs: const i32[:]) -> i64 {
    var total: i64 = 0;
    var i: i64 = 0;
    while i < xs.len {
        let x = xs[i];
        if x >= 0 {
            let wide: i64 = x;
            total += wide + 7;
        }
        i += 1;
    }
    if total > 2147483647 { return -1; }
    return total;
}
fn main() {}

export fn masked(xs: const i32[:]) -> i64 {
    var total: i64 = 0;
    var i: i64 = 0;
    while i < xs.len {
        let x = xs[i];
        let wide: i64 = x;
        var term: i64 = 0;
        if x >= 0 { term = wide + 7; }
        total += term;
        i += 1;
    }
    if total > 2147483647 { return -1; }
    return total;
}
