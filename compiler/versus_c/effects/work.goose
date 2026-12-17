struct Product { prefix: u64, digit: u64 }
fn describe(x: u64) -> Product {
    var rest = x;
    var sum: u64 = 0;
    var i: i64 = 0;
    while i < 6 {
        sum += rest % 10 * 3;
        rest = rest / 10;
        sum += rest % 10;
        rest = rest / 10;
        i += 1;
    }
    return Product { prefix: x / 1000000000 % 1000, digit: (10 - sum % 10) % 10 };
}

export fn report(both: i32, xs: const u64[:]) -> u64 {
    var i: i64 = 0;
    var sum: u64 = 0;
    if both == 0 {
        while i < xs.len {
            let p = describe(xs[i]);
            sum += p.prefix;
            i += 1;
        }
    } else {
        while i < xs.len {
            let p = describe(xs[i]);
            sum += p.prefix + p.digit;
            i += 1;
        }
    }
    return sum;
}
fn main() {}
