#[repr(C)]
#[derive(Clone, Copy)]
pub struct Item { id: i32, stock: i32 }
#[repr(C)]
pub struct Stack { data: *mut (), top: usize, depth: usize, capacity: usize }
#[repr(C)]
pub struct Frame { stack: *mut Stack, mark: usize, level: usize }
#[repr(C)]
pub struct Array { frame: Frame, len: usize, data: *mut Item }

extern "C" { fn abort() -> !; }

#[no_mangle]
pub unsafe extern "C" fn fn_work(a: &mut Array) -> usize {
    let items = std::slice::from_raw_parts_mut(a.data, a.len);
    let mut write = 0;
    for read in 0..items.len() {
        let item = items[read];
        if item.stock > 0 {
            let Some(dest) = items.get_mut(write) else { abort() };
            *dest = item;
            write += 1;
        }
    }
    if write > a.len { abort() }
    a.len = write;
    let f = &a.frame;
    let Some(stack) = f.stack.as_mut() else { abort() };
    if f.level != stack.depth || write > stack.capacity - f.mark { abort() }
    stack.top = f.mark + write;
    write
}
