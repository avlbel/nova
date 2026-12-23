// Manual Rust, byte slices. Valid UTF-8 is a precondition of every variant.
use std::{mem::MaybeUninit, slice};

#[repr(C)]
pub struct Token(usize, usize, usize, usize, usize);

fn newline(b: u8) -> bool { matches!(b, b'\n' | b'\r') }
fn lead(b: u8) -> bool { b & 0xc0 != 0x80 }
fn paired(a: u8, b: u8) -> bool {
    matches!((a,b), (b'!' | b'=' | b'<' | b'>', b'=') |
        (b'-', b'>') | (b'|',b'|') | (b'&',b'&'))
}

fn length(s: &[u8], quotes: &mut bool) -> (usize,usize) {
    let c = s[0];
    let mut k = 1;
    match c {
        b'_' | b'a'..=b'z' | b'A'..=b'Z' => {
            while k < s.len() && (s[k].is_ascii_alphanumeric() || s[k] == b'_') { k += 1 }
        }
        b'0'..=b'9' => {
            while k < s.len() && s[k].is_ascii_digit() { k += 1 }
        }
        b'"' if *quotes => {
            let mut width = 1;
            let mut escape = false;
            for &b in &s[1..] {
                if newline(b) { break }
                k += 1;
                width += lead(b) as usize;
                if !escape && b == b'"' { return (k,width) }
                escape = b == b'\\' && !escape;
            }
            *quotes = false;
            return (1,1)
        }
        128..=255 => {
            while k < s.len() && !lead(s[k]) { k += 1 }
            return (k,1)
        }
        _ if s.len() >= 2 && paired(c,s[1]) => k = 2,
        _ => {}
    }
    (k,k)
}

fn lex(s: &[u8], output: &mut [MaybeUninit<Token>]) -> Option<usize> {
    let mut dst = output.iter_mut();
    let (mut i, mut row, mut col, mut depth) = (0,1,1,0isize);
    let mut quotes = true;
    loop {
        if i == s.len() || newline(s[i]) {
            let start = i;
            if i < s.len() {
                i += if s[i..].starts_with(b"\r\n") { 2 } else { 1 };
            }
            if depth == 0 { dst.next()?.write(Token(start,i,row,col,1)); }
            if start == s.len() { break }
            row += 1;
            col = 1;
            quotes = true;
            continue
        }
        match s[i] {
            b' ' | b'\t' => { i += 1; col += 1; continue }
            b'/' if s[i..].starts_with(b"//") => {
                while i < s.len() && !newline(s[i]) {
                    col += lead(s[i]) as usize;
                    i += 1;
                }
                continue
            }
            b'(' | b'[' => depth += 1,
            b')' | b']' => depth -= 1,
            _ => {}
        }
        let (bytes,width) = length(&s[i..], &mut quotes);
        dst.next()?.write(Token(i,i+bytes,row,col,0));
        i += bytes;
        col += width;
    }
    dst.next()?.write(Token(i,i,0,0,2));
    let unused = dst.len();
    Some(output.len() - unused)
}

// Non-null disjoint areas valid for n input bytes and cap writable tokens.
#[no_mangle]
pub unsafe extern "C" fn scan(p: *const u8, n: usize, out: *mut MaybeUninit<Token>, cap: usize) -> usize {
    lex(slice::from_raw_parts(p,n), slice::from_raw_parts_mut(out,cap)).unwrap_or(usize::MAX)
}
