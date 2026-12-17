include!("../csv/parse.rs");

#[repr(C)]
pub struct Flight { hour: usize, miles: usize }

#[no_mangle]
pub unsafe extern "C" fn aggregate(data: *const Flight, n: usize, out: *mut usize) {
    let totals = std::slice::from_raw_parts_mut(out, 24);
    for row in std::slice::from_raw_parts(data, n) {
        if row.miles >= 1000 { totals[row.hour] += row.miles; }
    }
}
