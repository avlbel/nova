// The C driver supplies an aligned live buffer, even for an empty slice.
#[no_mangle]
pub unsafe extern "C" fn run(n: usize, data: *const u64) -> u64 {
    let events = std::slice::from_raw_parts(data, n);
    let (mut high, mut count, mut hash) = (0, 0, 0);
    for &event in events {
        let k = event % 251;
        high = high.max(k);
        count += u64::from(k >= 100);
        #[cfg(simple)]
        { hash += k; }
        #[cfg(not(simple))]
        { hash = (hash * 31 + k) % 1000003; }
    }
    high + count + hash
}
