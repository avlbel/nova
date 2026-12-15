export fn lines(n: u64, seed: u64, w: u64) -> u64 {
    var hash: u64 = 0;
    for i in n {
        var ends: u64[>..] = [];
        var text: u64[>..] = [];
        for j in 8 as u64 {
            let count = w + (seed + i + j) % 4;
            for k in count { text.push(65 + (seed + i + j + k) % 26); }
            ends.push(text.len as u64);
        }
        var score: u64 = 0;
        var j: u64 = 8;
        while j > 0 {
            j -= 1;
            var pos = ends[j];
            var start: u64 = 0;
            if j > 0 { start = ends[j - 1]; }
            while pos > start {
                pos -= 1;
                score += text[pos] * (j + 1);
            }
        }
        hash = (hash * 65537 + score) % 1000000007;
    }
    return hash;
}

fn main() {}
