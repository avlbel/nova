#[repr(C)]
pub struct Flight {
    hour: usize,
    miles: usize,
}

// The host supplies n readable rows, disjoint from the writable 96-word output.
#[no_mangle]
pub unsafe extern "C" fn aggregate(rows: *const Flight, n: usize, totals: *mut usize) {
    if n == 0 { return; }
    let out = &mut *totals.cast::<[usize; 96]>();
    for row in std::slice::from_raw_parts(rows, n) {
        let h = (row.hour + 5) % 24;
        match row.miles {
            0..500 => out[h + 24] += 1,
            500..1000 => out[h + 48] += 1,
            miles => {
                out[h + 72] += 1;
                out[h] += miles;
            }
        }
    }
}
