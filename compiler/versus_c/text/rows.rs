#[repr(C)]
pub struct Slice<T> { ptr: *const T, len: i64 }
extern "C" {
    fn built(size: u64);
    fn consumed();
}

#[no_mangle]
pub unsafe extern "C" fn work(data: Slice<u8>, ends: Slice<u32>,
                              queries: Slice<u32>, scan: u64) -> u64 {
    // The host guarantees valid slices until this call returns.
    let data = std::slice::from_raw_parts(data.ptr, data.len as usize);
    let ends = std::slice::from_raw_parts(ends.ptr, ends.len as usize);
    let queries = std::slice::from_raw_parts(queries.ptr, queries.len as usize);
    let mut rows = Vec::with_capacity(ends.len());
    let mut start = 0;
    for &end in ends {
        rows.push(data[start..end as usize].to_vec());
        start = end as usize;
    }
    built((rows.len()*size_of::<Vec<u8>>() + start) as u64);
    let mut h = 0u64;
    let mut visit = |row: &[u8]| {
        let total: u64 = row.iter().map(|&b| b as u64).sum();
        h = (h*65537+total+(row.len() as u64)*257)%1000000007;
    };
    if scan != 0 { for row in &rows { visit(row); } }
    for &i in queries { visit(&rows[i as usize]); }
    consumed();
    h
}
