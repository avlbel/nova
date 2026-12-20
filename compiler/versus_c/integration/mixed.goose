export fn apply(xs: const u64[:], dst: u64[:]) -> i64 {
    let steps = xs[0];
    var seed = xs[1];
    let width = xs[2];
    var parents: u32[>..] = [];
    parents.push(0);
    var i: u64 = 1;
    while i < width {
        parents.push(((i+1)/2) as u32);
        i += 1;
    }
    var hash: u64 = 0;
    i = 0;
    while i < steps {
        seed = (seed*48271+1)%2147483647;
        let a = seed%width;
        if a != 0 && seed/65536%4 == 0 {
            parents[a as! i64] = ((seed/width%a)+1) as u32;
        }
        var id = a+1;
        while id != 0 {
            hash = (hash*65537+id)%1000000007;
            id = parents[(id-1) as! i64];
        }
        i += 1;
    }
    var j: i64 = 197;
    var sum: u64 = 0;
    while j < xs.len {
        let index = xs[j]%65*3+4;
        sum += xs[index as! i64];
        j += 1;
    }
    dst[0] = hash;
    dst[1] = sum;
    return xs.len;
}
fn main() {}
