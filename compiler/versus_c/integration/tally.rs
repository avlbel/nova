#[no_mangle]
pub unsafe extern "C" fn batch(n: usize, xs: *const i32, dst: *mut usize) {
    let events = std::slice::from_raw_parts(xs,n);
    let mut low = 0;
    let mut later = 0;
    for (i,x) in events.iter().enumerate() {
        low += (*x < 0) as usize;
        later += (i > 1 && *x < 0) as usize;
    }
    *dst = low + later;
}
