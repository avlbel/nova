fn fee(x: u64) -> u64 {
    if x % 113 == 17 { x % 31 + 9 } else { x % 31 + 1 }
}

// The driver lends a valid aligned slice, even on an empty input.
#[no_mangle]
pub unsafe extern "C" fn run(n: usize, data: *const u64) -> u64 {
    let events = std::slice::from_raw_parts(data, n);
    let mut total: u64 = 0;
    for &x in events {
        let v = fee(x);
        total += v + v;
    }
    total
}
