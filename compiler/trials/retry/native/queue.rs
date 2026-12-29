// P3. По мотивам queue/solutions/rs1/queue.rs. Ключ служит индексом,
// id различает поколения, а jobs[width] замыкает двусвязный список.
#[derive(Clone, Copy, Default)]
struct Handle {
    key: usize,
    id: usize,
}

#[derive(Clone, Copy, Default)]
struct Job {
    id: usize,
    parent: Handle,
    prev: usize,
    next: usize,
}

struct Queue {
    jobs: Vec<Job>,
    root: usize,
}

impl Queue {
    fn new(width: usize) -> Self {
        let mut jobs = vec![Job::default(); width + 1];
        jobs[width].prev = width;
        jobs[width].next = width;
        Self { jobs, root: width }
    }

    fn lookup(&self, key: usize) -> Handle {
        Handle { key, id: self.jobs[key].id }
    }

    fn live(&self, handle: Handle) -> bool {
        handle.id != 0 && self.jobs[handle.key].id == handle.id
    }

    fn ready(&self, key: usize) -> bool {
        self.jobs[key].id != 0 && !self.live(self.jobs[key].parent)
    }

    fn unlink(&mut self, key: usize) {
        let left = self.jobs[key].prev;
        let right = self.jobs[key].next;
        self.jobs[left].next = right;
        self.jobs[right].prev = left;
    }

    fn link_before(&mut self, key: usize, right: usize) {
        let left = self.jobs[right].prev;
        self.jobs[key].prev = left;
        self.jobs[key].next = right;
        self.jobs[left].next = key;
        self.jobs[right].prev = key;
    }

    fn remove(&mut self, key: usize) -> usize {
        let id = self.jobs[key].id;
        if id != 0 {
            self.unlink(key);
            self.jobs[key].id = 0;
        }
        id
    }

    fn complete(&mut self) -> usize {
        let mut key = self.jobs[self.root].next;
        while key != self.root {
            if self.ready(key) {
                return self.remove(key);
            }
            key = self.jobs[key].next;
        }
        0
    }

    fn move_to_tail(&mut self, key: usize) -> usize {
        if !self.ready(key) {
            return 0;
        }
        if self.jobs[key].next != self.root {
            self.unlink(key);
            self.link_before(key, self.root);
        }
        self.jobs[key].id
    }
}

fn run(n: usize, seed: usize, width: usize) -> usize {
    let mut q = Queue::new(width);
    let mut bookmarks = vec![Handle::default(); width];
    let mut hash = 0;
    let mut r = seed;
    for i in 0..n {
        r = (r * 48271 + 1) % 2147483647;
        let op = r % 8;
        let a = r / 8 % width;
        let b = r / 65536 % width;
        let result = match op {
            0 if q.jobs[a].id != 0 => 0,
            0 | 1 => {
                let parent = if op == 1 {
                    q.remove(a);
                    q.lookup(b)
                } else {
                    Handle::default()
                };
                let front = op == 1 && i % 2 == 0;
                let right = if front { q.jobs[q.root].next } else { q.root };
                q.jobs[a].id = i + 1;
                q.jobs[a].parent = parent;
                q.link_before(a, right);
                i + 1
            }
            2 => q.remove(a),
            3 => q.complete(),
            4 => {
                bookmarks[b] = q.lookup(a);
                bookmarks[b].id
            }
            5 => {
                let mark = std::mem::take(&mut bookmarks[b]);
                if q.live(mark) { q.remove(mark.key) } else { 0 }
            }
            6 => {
                let key = match SELECTOR {
                    0 => a,
                    1 => b,
                    2 => (a + b) % width,
                    3 => (a + 1) % width,
                    _ => unreachable!(),
                };
                q.move_to_tail(key)
            }
            7 => {
                let mark = bookmarks[b];
                if q.live(mark) && q.ready(mark.key) { mark.id } else { 0 }
            }
            _ => unreachable!(),
        };
        hash = (hash * MULT + result) % 1000000007;
    }
    hash
}
