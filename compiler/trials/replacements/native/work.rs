#[no_mangle]
pub extern "C" fn fn_apply(mut pack: usize, n: usize, mut live: bool) -> usize {
    let mut sum = 0usize;
    #[cfg(not(A))]
    let mut x = 0usize;
    for _ in 0..n {
        let d = pack % 8;
        pack /= 8;
        #[cfg(A)]
        if d == 0 {
            live = false;
        } else if !live {
            if d == 4 && sum != 0 { sum -= 1; }
            live = d >= 5;
        } else {
            sum += if d >= 5 { 3 } else { 1 };
            live = d < 6;
        }
        #[cfg(B)]
        if !live {
            live = d == 1;
        } else if d != 7 && d != 0 {
            x += 1;
        } else {
            if d == 7 {
                live = x != 0;
                if x >= 2 { sum += 2; }
            }
            sum += x;
            x = 0;
        }
        #[cfg(C)]
        if d == 0 || d == 7 {
            live = d == 7;
            x = 0;
        } else if live && d == 3 && x != 0 {
            sum -= x;
            x = 0;
        } else if !live || d != 6 {
            x = if !live { d } else if d > 2 { d - 2 } else { 1 };
            sum += x;
        }
        #[cfg(D)]
        if d == 0 { x = 0; }
        else if d == 7 { live = !live; }
        else if d == 6 {
            if live && x != 0 { sum += x; live = false; }
            else { sum = 0; }
            x = 0;
        } else if x == 0 || (live && x > d) { x = d; }
        else {
            sum += d + if live { x } else { 0 };
            x = 0;
        }
    }
    #[cfg(B)]
    { sum += x; }
    #[cfg(D)]
    if !live { sum += x; }
    sum
}
