#[no_mangle]
pub unsafe extern "C" fn batch(n: usize, xs: *const usize, dst: *mut usize) {
    let events = std::slice::from_raw_parts(xs,n);
    let mut total = 0;
    let mut alerts = 0;
    for x in events {
        let k = 3 * (x % 1009) + 7;
        total += k;
        alerts += (k > 1700) as usize;
    }
    *dst = total + alerts;
}
