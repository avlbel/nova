// The same bounded inputs as work.c.
const K: usize = WIDTH;
const ROUNDS: usize = TIMES;
fn batch(xs: &[i32], sign: i32) -> i32 {
    let mut buf = [[0i32; 128]; K];
    if cfg!(shared) {
        for (j, a) in buf.iter_mut().enumerate() {
            for (i, &x) in xs.iter().enumerate() {
                a[i] = x + (j + 1) as i32;
            }
        }
    } else {
        for (i, &x) in xs.iter().enumerate() {
            for (j, a) in buf.iter_mut().enumerate() {
                a[i] = x + sign * ((j + 1) as i32);
            }
        }
    }
    let mut total = 0;
    for i in (0..xs.len()).rev() {
        for a in &buf {
            total += a[i];
        }
    }
    total
}

#[no_mangle]
pub unsafe extern "C" fn run(_op: i32, p: *const i32, n: usize) -> i64 {
    let mut xs = std::slice::from_raw_parts(p, n);
    let mut outer = [0i32; 128];
    if cfg!(nested) {
        outer[..n].copy_from_slice(xs);
        xs = &outer[..n];
    }
    let mut r = 0;
    for t in 0..ROUNDS {
        r += batch(xs, if cfg!(branches) && t % 2 == 1 { -1 } else { 1 });
    }
    i64::from(r)
}
