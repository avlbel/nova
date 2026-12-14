pub fn peak(n: usize, seed: usize) -> usize {
    let width = seed % 64 + 1;
    let mut ring = [0; 64];
    let (mut total, mut best) = (0, 0);
    for i in 0..n {
        let x = (i * 73 + seed) % 997;
        let slot = i % width;
        total -= ring[slot];
        ring[slot] = x;
        total += x;
        if i + 1 >= width {
            best = best.max(total);
        }
    }
    best
}
