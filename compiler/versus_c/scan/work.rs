fn space(x: u8) -> bool {
    matches!(x, 9 | 10 | 13 | 32)
}
fn strings(s: &[u8]) -> usize {
    let n = s.len();
    let mut i = 0;
    let mut result = 1;
    while i < n && space(s[i]) {
        i += 1;
    }
    if i == n || s[i] != 91 {
        return 0;
    }
    i += 1;
    loop {
        while i < n && space(s[i]) {
            i += 1;
        }
        if i == n {
            return 0;
        }
        if result == 1 && s[i] == 93 {
            break;
        }
        if s[i] != 34 {
            return 0;
        }
        i += 1;
        loop {
            while i < n && s[i] != 34 && s[i] != 92 && s[i] >= 32 {
                i += 1;
            }
            if i == n || s[i] < 32 {
                return 0;
            }
            let ch = s[i];
            i += 1;
            if ch == 34 {
                break;
            }
            if i == n {
                return 0;
            }
            let e = s[i];
            i += 1;
            if e == 117 {
                for _ in 0..4 {
                    if i == n || !s[i].is_ascii_hexdigit() {
                        return 0;
                    }
                    i += 1;
                }
            } else if !matches!(e, 34 | 92 | 47 | 98 | 102 | 110 | 114 | 116) {
                return 0;
            }
        }
        result += 1;
        while i < n && space(s[i]) {
            i += 1;
        }
        if i == n {
            return 0;
        }
        if s[i] == 93 {
            break;
        }
        if s[i] != 44 {
            return 0;
        }
        i += 1;
    }
    i += 1;
    while i < n && space(s[i]) {
        i += 1;
    }
    if i == n {
        result
    } else {
        0
    }
}

// Driver provides valid UTF-8 or n aligned integers and a separate output buffer.
#[no_mangle]
pub unsafe extern "C" fn run(op: i32, p: *const u8, n: usize, out: *mut i32) -> usize {
    let mut count = 0;
    if op == 4 {
        let x = std::slice::from_raw_parts(p.cast::<i32>(), n);
        let y = std::slice::from_raw_parts_mut(out, n);
        for &v in x {
            if v >= 0 {
                y[count] = v;
                count += 1;
            }
        }
        return count;
    }
    let s = std::slice::from_raw_parts(p, n);
    match op {
        0 => strings(s),
        1 => s
            .split(|&v| v == 10)
            .filter(|line| line.starts_with(b"ERR "))
            .count(),
        2 => std::str::from_utf8_unchecked(s).matches("ERR ").count(),
        _ => std::str::from_utf8_unchecked(s).chars().count(),
    }
}
