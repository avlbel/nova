struct Status { low: u64, active: u64 }
fn describe(x: u64) -> Status {
    var rest = x;
    var sum: u64 = 0;
    var i: i64 = 0;
    while i < 64 {
        sum += rest % 2;
        rest /= 2;
        i += 1;
    }
    return Status { low: x % 256, active: sum };
}

export fn report(both: i32, xs: const u64[:]) -> u64 {
    var i: i64 = 0;
    var sum: u64 = 0;
    if both == 0 {
        while i < xs.len {
            let p = describe(xs[i]);
            sum += p.low;
            i += 1;
        }
    } else {
        while i < xs.len {
            let p = describe(xs[i]);
            sum += p.low + p.active;
            i += 1;
        }
    }
    return sum;
}
fn main() {}
