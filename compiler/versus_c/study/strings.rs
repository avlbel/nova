#[no_mangle]
pub extern "C" fn fn_run(n: usize, seed: usize, w: usize) -> usize {
    let mut hash = 0;
    for i in 0..n {
        let words: [String; 8] = std::array::from_fn(|j| {
            let count = w + (seed+i+j)%4;
            let mut word = String::with_capacity(count);
            for k in 0..count {
                word.push((65+(seed+i+j+k)%26) as u8 as char);
            }
            word
        });
        let mut score = 0;
        for (j,word) in words.iter().enumerate() {
            for ch in word.bytes().rev() { score += ch as usize*(j+1); }
        }
        hash = (hash*65537+score)%1000000007;
    }
    hash
}
