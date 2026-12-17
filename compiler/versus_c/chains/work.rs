#[no_mangle]
pub unsafe extern "C" fn run(op: i32, p: *const i32, n: usize) -> i64 {
    let xs = std::slice::from_raw_parts(p, n);
    let mut r = 0i64;
    let mut bad = false;
    let mut found = false;
    match op {
        0..=3 => {
            let d = match op {
                0 => 0,
                1 => 7,
                _ => 21,
            };
            r = xs
                .iter()
                .map(|&x| if x >= 0 { i64::from(x as u32 + d) } else { 0 })
                .sum();
        }
        4 | 5 => {
            for &x in xs {
                bad |= x > i32::MAX - 7;
                r += if (-7..193).contains(&x) {
                    if op == 4 {
                        i64::from(x) + 14
                    } else {
                        1
                    }
                } else {
                    0
                };
            }
        }
        6 => {
            for &x in xs {
                bad |= x > i32::MAX - 7;
                r = r.max(if (0..193).contains(&x) {
                    i64::from(x) + 7
                } else {
                    0
                });
            }
        }
        7 => {
            r = i64::from(xs.iter().copied().min().unwrap_or(0))
                .saturating_add(7)
                .min(0)
        }
        8 => {
            for &x in xs {
                bad |= x > i32::MAX - 7;
                found |= x == 10;
                r += i64::from(!found && x >= -7);
            }
        }
        9 => {
            for &x in xs {
                r += if x < 200 { i64::from(x) + 7 } else { 0 };
                if i32::try_from(r).is_err() {
                    return i64::MIN;
                }
            }
        }
        _ => unreachable!(),
    }
    if bad || r > i64::from(i32::MAX) {
        i64::MIN
    } else {
        r
    }
}
