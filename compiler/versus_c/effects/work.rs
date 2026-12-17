struct Product { prefix: u64, digit: u64 }

fn describe(x: u64) -> Product {
    let (mut rest, mut sum) = (x, 0);
    for _ in 0..6 {
        sum += rest % 10 * 3;
        rest /= 10;
        sum += rest % 10;
        rest /= 10;
    }
    Product { prefix: x / 1000000000 % 1000, digit: (10 - sum % 10) % 10 }
}

// The driver passes n initialized, aligned u64 values.
#[no_mangle]
pub unsafe extern "C" fn run(both: i32, p: *const u64, n: usize) -> u64 {
    let rows = std::slice::from_raw_parts(p, n).iter().copied().map(describe);
    if both == 0 { rows.map(|p| p.prefix).sum() }
    else { rows.map(|p| p.prefix + p.digit).sum() }
}
