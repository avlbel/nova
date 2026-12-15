export fn strings(n: u64, seed: u64, w: u64) -> u64 {
    var hash: u64 = 0;
    for i in n {
        var words: u8[][>..] = [];
        for j in 8 as u64 {
            let count = w + (seed + i + j) % 4;
            var word: u8[>..] = [];
            for k in count { word.push((65 + (seed + i + j + k) % 26) as! u8); }
            words.push(copy(word));
        }
        var score: u64 = 0;
        var j: u64 = 0;
        for word in words {
            j += 1;
            var pos = word.len;
            while pos > 0 {
                pos -= 1;
                score += (word[pos] as u64) * j;
            }
        }
        hash = (hash * 65537 + score) % 1000000007;
    }
    return hash;
}
fn main() {}
