export fn apply(xs: const u64[:], dst: u64[:]) -> i64 {
    var total:u64 = 0;
    var alerts:u64 = 0;
    var i:i64 = 0;
    while i < xs.len {
        let k = 3 * (xs[i] % 1009) + 7;
        total += k;
        if k > 1700 { alerts += 1; }
        i += 1;
    }
    dst[0] = total + alerts;
    return xs.len;
}
fn main() {}
