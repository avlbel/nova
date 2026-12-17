#[no_mangle]
pub unsafe extern "C" fn run(p: *const i32, n: usize) -> i64 {
    let xs = std::slice::from_raw_parts(p, n);
    #[cfg(masked)]
    let total: i64 = xs
        .iter()
        .map(|&x| if x >= 0 { i64::from(x as u32 + 7) } else { 0 })
        .sum();
    #[cfg(not(masked))]
    let total: i64 = xs
        .iter()
        .filter(|&&x| x >= 0)
        .map(|&x| i64::from(x) + 7)
        .sum();
    if total > i64::from(i32::MAX) {
        -1
    } else {
        total
    }
}
