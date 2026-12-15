#[no_mangle]
pub extern "C" fn fn_run(n: usize, seed: usize, w: usize) -> usize {
    let mut hash = 0;
    for i in 0..n {
        let mut ends = Vec::with_capacity(8);
        let mut text = Vec::with_capacity(8*(w+3));
        for j in 0..8 {
            let count = w + (seed+i+j)%4;
            for k in 0..count { text.push(65+(seed+i+j+k)%26); }
            ends.push(text.len());
        }
        let mut score = 0;
        for j in (0..8).rev() {
            let start = if j>0 { ends[j-1] } else { 0 };
            for pos in (start..ends[j]).rev() { score += text[pos]*(j+1); }
        }
        hash = (hash*65537+score)%1000000007;
    }
    hash
}
