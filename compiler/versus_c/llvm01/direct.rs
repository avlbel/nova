#[repr(C)]
pub struct Item { id: i32, stock: i32 }
#[repr(C)]
pub struct Frame { stack: *mut (), mark: usize, level: usize }
#[repr(C)]
pub struct Array { frame: Frame, len: usize, data: *const Item }
#[repr(C)]
pub struct Totals { count: usize, times: i64, values: i64 }

#[no_mangle]
pub unsafe extern "C" fn fn_work(a: &Array) -> Totals {
    let rows = std::slice::from_raw_parts(a.data, a.len);
    let mut s = Totals { count: 0, times: 0, values: 0 };
    for pair in rows.windows(2) {
        if pair[0].id > pair[1].id {
            s.count += 1;
            s.times += i64::from(pair[0].id);
            s.values += i64::from(pair[0].stock);
        }
    }
    s
}
