struct Status { low: u64, active: u64 }

fn describe(x: u64) -> Status {
    let (mut rest, mut sum) = (x, 0);
    for _ in 0..64 {
        sum += rest % 2;
        rest /= 2;
    }
    Status { low: x % 256, active: sum }
}

// The driver passes n initialized, aligned u64 values.
#[no_mangle]
pub unsafe extern "C" fn run(both: i32, p: *const u64, n: usize) -> u64 {
    let rows = std::slice::from_raw_parts(p, n).iter().copied().map(describe);
    if both == 0 { rows.map(|p| p.low).sum() }
    else { rows.map(|p| p.low + p.active).sum() }
}
