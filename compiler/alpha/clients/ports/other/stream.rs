//! Rust 2021. All stream operations use safe, borrowed slices.
#![no_std]

use core::slice;

extern "C" {
    fn abort() -> !;
}

#[panic_handler]
fn panic(_: &core::panic::PanicInfo<'_>) -> ! {
    // SAFETY: Linux libc abort takes no arguments and does not return.
    unsafe { abort() }
}

#[cfg(any(task = "3", task = "4"))]
fn decimal(mut value: u64, dst: &mut [u8]) -> usize {
    let mut digits = [0; 20];
    let mut pos = digits.len();
    loop {
        pos -= 1;
        digits[pos] = b'0' + (value % 10) as u8;
        value /= 10;
        if value == 0 {
            break;
        }
    }
    let count = digits.len() - pos;
    dst[..count].copy_from_slice(&digits[pos..]);
    count
}

#[cfg(task = "1")]
fn step(state: &mut [u64; 8], src: &[u8], dst: &mut [u8]) -> usize {
    let mut space = state[0] != 0;
    let mut k = 0;
    for &c in src {
        let next = matches!(c, b' ' | b'\t');
        if !next || !space {
            dst[k] = if next { b' ' } else { c };
            k += 1;
        }
        space = next;
    }
    state[0] = u64::from(space);
    k
}

#[cfg(task = "2")]
fn step(state: &mut [u64; 8], src: &[u8], dst: &mut [u8]) -> usize {
    let mut escape = state[0] != 0;
    let mut k = 0;
    for &c in src {
        let value = if escape {
            escape = false;
            match c {
                b'n' => b'\n',
                b't' => b'\t',
                b'\\' => b'\\',
                other => {
                    dst[k] = b'\\';
                    k += 1;
                    other
                }
            }
        } else if c == b'\\' {
            escape = true;
            continue;
        } else {
            c
        };
        dst[k] = value;
        k += 1;
    }
    if src.is_empty() && escape {
        dst[k] = b'\\';
        k += 1;
    }
    state[0] = u64::from(escape);
    k
}

#[cfg(task = "3")]
fn step(state: &mut [u64; 8], src: &[u8], dst: &mut [u8]) -> usize {
    let Some(&first) = src.first() else {
        let k = decimal(state[0], dst);
        dst[k] = b'\n';
        return k + 1;
    };
    // Previous byte plus one, or zero at the beginning of the stream.
    let boundary = state[1] == u64::from(first) + 1;
    let pairs = src.windows(2).filter(|pair| pair[0] == pair[1]).count();
    state[0] += pairs as u64 + u64::from(boundary);
    state[1] = u64::from(src[src.len() - 1]) + 1;
    0
}

#[cfg(task = "4")]
fn step(state: &mut [u64; 8], src: &[u8], dst: &mut [u8]) -> usize {
    if src.is_empty() {
        let mut k = 0;
        for (i, &value) in state[..3].iter().enumerate() {
            k += decimal(value, &mut dst[k..]);
            dst[k] = if i == 2 { b'\n' } else { b' ' };
            k += 1;
        }
        return k;
    }
    let mut inside = state[3] != 0;
    let (mut lines, mut words) = (0_u64, 0_u64);
    for &c in src {
        lines += u64::from(c == b'\n');
        let space = matches!(c, b' ' | 9..=13);
        words += u64::from(!space && !inside);
        inside = !space;
    }
    state[0] += lines;
    state[1] += words;
    state[2] += src.len() as u64;
    state[3] = u64::from(inside);
    0
}

#[cfg(task = "5")]
fn step(state: &mut [u64; 8], src: &[u8], dst: &mut [u8]) -> usize {
    let mut pending = state[0] != 0;
    let mut k = 0;
    for &c in src {
        if pending && c != b'\n' {
            dst[k] = b'\r';
            k += 1;
        }
        pending = c == b'\r';
        if !pending {
            dst[k] = c;
            k += 1;
        }
    }
    if src.is_empty() && pending {
        dst[k] = b'\r';
        k += 1;
    }
    state[0] = u64::from(pending);
    k
}

/// # Safety
/// Caller provides three non-overlapping, aligned buffers valid for this call:
/// eight writable, initialized u64s, n readable bytes (n <= 4096, non-null even
/// at EOF) and 8192 writable, initialized bytes. No concurrent access to mutable
/// buffers. State starts at zero and the total stream length fits in u64.
#[no_mangle]
pub unsafe extern "C" fn process(
    state: *mut u64,
    input: *const u8,
    n: usize,
    output: *mut u8,
) -> usize {
    // SAFETY: The C driver allocates these buffers and enforces the above contract.
    let (s, src, dst) = unsafe {
        (
            &mut *state.cast::<[u64; 8]>(),
            slice::from_raw_parts(input, n),
            slice::from_raw_parts_mut(output, 8192),
        )
    };
    step(s, src, dst)
}
