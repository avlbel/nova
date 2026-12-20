export fn apply(xs: const u64[:], dst: u64[:]) -> i64 {
    var high:u64 = 0;
    var count:u64 = 0;
    var hash:u64 = 0;
    var i:i64 = 0;
    while i < xs.len {
        let k = xs[i] % 251;
        if k > high { high = k; }
        if k >= 100 { count += 1; }
        hash = (hash * 31 + k) % 1000003;
        i+=1;
    }
    dst[0] = high+count+hash;
    return xs.len;
}
fn main() {}
