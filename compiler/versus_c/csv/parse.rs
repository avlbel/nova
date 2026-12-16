#[repr(C)]
pub struct Slice<T> { data: *const T, len: i64 }
fn view<T>(v: &[T]) -> Slice<T> {
    Slice { data: v.as_ptr(), len: v.len() as i64 }
}
extern "C" {
    fn publish(bytes: Slice<u8>, cuts: Slice<u32>, rows: Slice<u64>);
}

#[no_mangle]
pub unsafe extern "C" fn parse(input: Slice<u8>) -> u64 {
    // The host keeps the input alive and bounds its length to 8 MiB.
    let s = std::slice::from_raw_parts(input.data, input.len as usize);
    let mut bytes = Vec::new();
    let mut cuts = vec![0u32];
    let mut rows = Vec::new();
    let mut i = 0;
    while i < s.len() {
        if !matches!(s[i], b'\r' | b'\n') {
            loop {
                if s.get(i) == Some(&b'"') {
                    i += 1;
                    loop {
                        let start = i;
                        while i < s.len() && s[i] != b'"' { i += 1; }
                        if i == s.len() { return 0; }
                        bytes.extend_from_slice(&s[start..i]);
                        i += 1;
                        if s.get(i) != Some(&b'"') { break; }
                        bytes.push(b'"');
                        i += 1;
                    }
                } else {
                    let start = i;
                    while i < s.len() && !matches!(s[i], b',' | b'\r' | b'\n') {
                        if s[i] == b'"' { return 0; }
                        i += 1;
                    }
                    bytes.extend_from_slice(&s[start..i]);
                }
                cuts.push(bytes.len() as u32);
                if s.get(i) != Some(&b',') { break; }
                i += 1;
            }
        }
        rows.push((cuts.len()-1) as u64);
        if i < s.len() {
            let b = s[i];
            if !matches!(b, b'\r' | b'\n') { return 0; }
            i += 1;
            if b == b'\r' && s.get(i) == Some(&b'\n') { i += 1; }
        }
    }
    publish(view(&bytes), view(&cuts), view(&rows));
    1
}
