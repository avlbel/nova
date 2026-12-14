pub fn dedup(n: usize, seed: usize) -> usize {
    let mut last = [0; 257];
    let ttl = 100 + seed % 300;
    let mut sum = 0;
    for i in 0..n {
        let key = (i * 37 + i / 7 + seed) % 257;
        if last[key] == 0 || i + 1 - last[key] >= ttl {
            last[key] = i + 1;
            sum += (i + 1) * (key + 1);
        }
    }
    sum
}
