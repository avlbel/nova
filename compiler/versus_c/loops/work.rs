// Buffers are disjoint, aligned and contain n initialized elements.
#[no_mangle]
pub unsafe extern "C" fn run(op: i32, p: *const u8, n: usize, dst: *mut i32) -> usize {
    if op >= 5 {
        let s = std::slice::from_raw_parts(p, n);
        if op == 5 {
            return s.iter().position(|&x| x == 10).unwrap_or(n);
        }
        return s.iter().filter(|&&x| x == 10).count();
    }
    let xs = std::slice::from_raw_parts(p.cast::<i32>(), n);
    match op {
        0 => xs.iter().position(|&x| x == 17).unwrap_or(n),
        1 => xs.iter().filter(|&&x| x >= 0).count(),
        2 => {
            let out = std::slice::from_raw_parts_mut(dst, n);
            let mut used = 0;
            for &x in xs {
                if x >= 0 {
                    out[used] = x;
                    used += 1;
                }
            }
            used
        }
        3 => {
            let out = std::slice::from_raw_parts_mut(dst, n);
            for (p, &x) in out.iter_mut().zip(xs) {
                *p = x.checked_add(7).unwrap();
            }
            n
        }
        _ => xs.iter().copied().fold(0, i32::max) as usize,
    }
}
