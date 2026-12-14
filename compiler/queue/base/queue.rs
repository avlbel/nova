struct Job {
    key: usize,
    id: usize,
}

fn find(q: &[Job], key: usize) -> Option<usize> {
    q.iter().position(|job| job.key == key)
}

#[no_mangle]
pub extern "C" fn run(n: usize, seed: usize, width: usize) -> usize {
    let mut q = Vec::with_capacity(width);
    let mut hash = 0;
    let mut r = seed;
    for i in 0..n {
        r = (r * 48271 + 1) % 2147483647;
        let op = r % 8;
        let a = r / 8 % width;
        let b = r / 65536 % width;
        let mut result = 0;
        let at = find(&q, a);
        if op == 0 && at.is_none() {
            result = i + 1;
            q.push(Job { key: a, id: result });
        }
        if op == 2 {
            if let Some(j) = at {
                result = q.remove(j).id;
            }
        }
        if op == 3 && !q.is_empty() {
            result = q.remove(0).id;
        }
        if op == 6 {
            if let Some(j) = at {
                result = q[j].id;
            }
        }
        hash = (hash * 65537 + result) % 1000000007;
    }
    hash
}
