#[no_mangle]
pub unsafe extern "C" fn batch(len: usize, p: *const usize, dst: *mut usize) {
    let xs = std::slice::from_raw_parts(p, len);
    let (steps, mut seed, width) = (xs[0], xs[1], xs[2]);
    let mut parents = [0u32; 4096];
    for i in 1..width {
        parents[i] = ((i + 1) / 2) as u32;
    }
    let mut hash = 0;
    for _ in 0..steps {
        seed = (seed * 48271 + 1) % 2147483647;
        let a = seed % width;
        if a != 0 && (seed >> 16) % 4 == 0 {
            parents[a] = (1 + seed / width % a) as u32;
        }
        let mut id = a + 1;
        while id != 0 {
            hash = (hash * 65537 + id) % 1000000007;
            id = parents[id - 1] as usize;
        }
    }
    let weights = &xs[3..197];
    let sum = xs[197..].iter().map(|x| weights[x % 65 * 3 + 1]).sum();
    *dst = hash;
    *dst.add(1) = sum;
}
