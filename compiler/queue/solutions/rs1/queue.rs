#[derive(Clone, Copy)]
struct Handle {
    key: usize,
    id: usize,
}

#[derive(Clone, Copy)]
struct Job {
    id: usize,
    dependency: Option<Handle>,
    prev: Option<usize>,
    next: Option<usize>,
}

struct Queue {
    jobs: Vec<Option<Job>>,
    head: Option<usize>,
    tail: Option<usize>,
}

impl Queue {
    fn lookup(&self, key: usize) -> Option<Handle> {
        self.jobs[key].map(|job| Handle { key, id: job.id })
    }

    fn live(&self, handle: Handle) -> bool {
        self.jobs[handle.key].map(|job| job.id) == Some(handle.id)
    }

    fn link(&mut self, prev: Option<usize>, next: Option<usize>) {
        if let Some(key) = prev {
            self.jobs[key].as_mut().unwrap().next = next;
        } else {
            self.head = next;
        }
        if let Some(key) = next {
            self.jobs[key].as_mut().unwrap().prev = prev;
        } else {
            self.tail = prev;
        }
    }

    fn insert(&mut self, key: usize, id: usize, dependency: Option<Handle>, front: bool) {
        let (prev, next) = if front { (None, self.head) } else { (self.tail, None) };
        self.jobs[key] = Some(Job { id, dependency, prev, next });
        self.link(prev, Some(key));
        self.link(Some(key), next);
    }

    fn remove(&mut self, key: usize) -> usize {
        if let Some(job) = self.jobs[key].take() {
            self.link(job.prev, job.next);
            job.id
        } else {
            0
        }
    }

    fn complete(&mut self) -> usize {
        let mut current = self.head;
        while let Some(key) = current {
            let job = self.jobs[key].unwrap();
            if !job.dependency.map_or(false, |handle| self.live(handle)) {
                return self.remove(key);
            }
            current = job.next;
        }
        0
    }
}

#[no_mangle]
pub extern "C" fn run(n: usize, seed: usize, width: usize) -> usize {
    let mut q = Queue { jobs: vec![None; width], head: None, tail: None };
    let mut bookmarks = vec![None; width];
    let mut hash = 0;
    let mut r = seed;
    for i in 0..n {
        r = (r * 48271 + 1) % 2147483647;
        let op = r % 8;
        let a = r / 8 % width;
        let b = r / 65536 % width;
        let mut result = 0;
        if op == 0 && q.jobs[a].is_none() {
            result = i + 1;
            q.insert(a, result, None, false);
        }
        if op == 1 {
            q.remove(a);
            let dependency = q.lookup(b);
            result = i + 1;
            q.insert(a, result, dependency, i % 2 == 0);
        }
        if op == 2 {
            result = q.remove(a);
        }
        if op == 3 {
            result = q.complete();
        }
        if op == 4 {
            bookmarks[b] = q.lookup(a);
            result = bookmarks[b].map_or(0, |handle| handle.id);
        }
        if op == 5 {
            if let Some(handle) = bookmarks[b].take() {
                if q.live(handle) {
                    result = q.remove(handle.key);
                }
            }
        }
        if op == 6 {
            result = q.lookup(a).map_or(0, |handle| handle.id);
        }
        if op == 7 {
            if let Some(handle) = bookmarks[b] {
                if q.live(handle) {
                    result = handle.id;
                }
            }
        }
        hash = (hash * 65537 + result) % 1000000007;
    }
    hash
}
