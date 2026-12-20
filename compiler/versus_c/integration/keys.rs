#[no_mangle]
pub unsafe extern "C" fn batch(n: usize, xs: *const usize, dst: *mut usize) {
    let events = std::slice::from_raw_parts(xs,n);
    let mut high = 0;
    let mut count = 0;
    let mut hash = 0;
    for x in events {
        let k = x % 251;
        high = high.max(k);
        count += (k >= 100) as usize;
        hash = (hash * 31 + k) % 1000003;
    }
    *dst = high + count + hash;
}
