export fn apply(xs: const i32[:], dst: u64[:]) -> i64 {
    var low:u64 = 0;
    var later:u64 = 0;
    var i:i64 = 0;
    while i < xs.len {
        if xs[i] < 0 { low += 1; }
        if i > 1 && xs[i] < 0 { later += 1; }
        i+=1;
    }
    dst[0] = low+later;
    return xs.len;
}
fn main() {}
