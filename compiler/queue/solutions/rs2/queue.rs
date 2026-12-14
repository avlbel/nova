use std::collections::BTreeSet;

struct Job {
    id: usize,
    order: usize,
    parent: Option<usize>,
}

struct Queue {
    jobs: Vec<Option<Job>>,
    ready: BTreeSet<(usize, usize)>,
    blocked: BTreeSet<(usize, usize)>,
}

impl Queue {
    fn id(&self, key: usize) -> usize {
        self.jobs[key].as_ref().map_or(0, |job| job.id)
    }

    fn insert(&mut self, key: usize, id: usize, order: usize, parent: Option<usize>) {
        if let Some(p) = parent {
            self.blocked.insert((p, key));
        } else {
            self.ready.insert((order, key));
        }
        self.jobs[key] = Some(Job { id, order, parent });
    }

    fn remove(&mut self, key: usize) -> usize {
        let job = match self.jobs[key].take() {
            Some(job) => job,
            None => return 0,
        };
        if let Some(p) = job.parent {
            self.blocked.remove(&(p, key));
        } else {
            self.ready.remove(&(job.order, key));
        }
        // Release all children before this key can be reused.
        while let Some((_, child)) = self.blocked.range((key, 0)..(key + 1, 0)).next().copied() {
            self.blocked.remove(&(key, child));
            let dependent = self.jobs[child].as_mut().unwrap();
            dependent.parent = None;
            self.ready.insert((dependent.order, child));
        }
        job.id
    }
}

#[no_mangle]
pub extern "C" fn run(n: usize, seed: usize, width: usize) -> usize {
    let mut q = Queue {
        jobs: (0..width).map(|_| None).collect(),
        ready: BTreeSet::new(),
        blocked: BTreeSet::new(),
    };
    let mut bookmarks = vec![(0, 0); width];
    let mut hash = 0;
    let mut r = seed;
    for i in 0..n {
        r = (r * 48271 + 1) % 2147483647;
        let op = r % 8;
        let a = r / 8 % width;
        let b = r / 65536 % width;
        let mut result = 0;
        if op == 0 && q.id(a) == 0 {
            result = i + 1;
            q.insert(a, result, n + result, None);
        }
        if op == 1 {
            q.remove(a);
            let parent = if q.id(b) == 0 { None } else { Some(b) };
            result = i + 1;
            // Front ranks decrease, tail ranks increase.
            let order = if i % 2 == 0 { n - result } else { n + result };
            q.insert(a, result, order, parent);
        }
        if op == 2 {
            result = q.remove(a);
        }
        if op == 3 {
            if let Some((_, key)) = q.ready.iter().next().copied() {
                result = q.remove(key);
            }
        }
        if op == 4 {
            result = q.id(a);
            bookmarks[b] = (a, result);
        }
        if op == 5 || op == 7 {
            let (key, id) = bookmarks[b];
            if op == 5 {
                bookmarks[b] = (0, 0);
            }
            if id != 0 && q.id(key) == id {
                result = if op == 5 { q.remove(key) } else { id };
            }
        }
        if op == 6 {
            result = q.id(a);
        }
        hash = (hash * 65537 + result) % 1000000007;
    }
    hash
}
