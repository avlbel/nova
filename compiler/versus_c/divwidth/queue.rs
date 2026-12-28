use std::cell::RefCell;

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct Ticket { key: u32, id: u32 }

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct Job { id: u32, dep: Ticket, prev: u32, next: u32 }

const _: () = assert!(size_of::<Job>() == 20 && size_of::<Ticket>() == 8);
const NIL: u32 = u32::MAX;

thread_local! {
    static BUFFERS: RefCell<(Vec<Job>, Vec<Ticket>)> = const {
        RefCell::new((Vec::new(), Vec::new()))
    };
}

fn valid(jobs: &[Job], t: Ticket) -> bool {
    t.id != 0 && jobs[t.key as usize].id == t.id
}

#[no_mangle]
pub extern "C" fn queue(n: usize, mut r: usize, w: usize) -> usize {
    BUFFERS.with_borrow_mut(|(jobs, marks)| {
        jobs.clear();
        marks.clear();
        jobs.resize(w, Job::default());
        marks.resize(w, Ticket::default());
        let (mut head, mut tail) = (NIL, NIL);
        let mut hash = 0;
        for i in 0..n {
            r = (r * 48271 + 1) % 2147483647;
            let op = r % 8;
            let mut a = ((r >> 3) % w) as u32;
            let b = (r >> 16) % w;
            let mut result = 0;
            if op == 3 {
                a = head;
                while a != NIL && valid(jobs, jobs[a as usize].dep) {
                    a = jobs[a as usize].next;
                }
            } else if op == 4 {
                marks[b] = Ticket { key: a, id: jobs[a as usize].id };
            } else if op == 5 || op == 7 {
                a = if valid(jobs, marks[b]) { marks[b].key } else { NIL };
                if op == 5 { marks[b] = Ticket::default(); }
            }
            let k = a as usize;
            if a != NIL && jobs[k].id != 0 && op != 0 {
                let job = jobs[k];
                result = job.id as usize;
                if matches!(op, 1 | 2 | 3 | 5) {
                    if job.prev != NIL { jobs[job.prev as usize].next = job.next; }
                    else { head = job.next; }
                    if job.next != NIL { jobs[job.next as usize].prev = job.prev; }
                    else { tail = job.prev; }
                    jobs[k].id = 0;
                }
            }
            if op == 1 || (op == 0 && jobs[k].id == 0) {
                let dep = if op == 1 {
                    Ticket { key: b as u32, id: jobs[b].id }
                } else { Ticket::default() };
                result = i + 1;
                if op == 1 && i % 2 == 0 {
                    jobs[k] = Job { id: result as u32, dep, prev: NIL, next: head };
                    if head != NIL { jobs[head as usize].prev = a; }
                    else { tail = a; }
                    head = a;
                } else {
                    jobs[k] = Job { id: result as u32, dep, prev: tail, next: NIL };
                    if tail != NIL { jobs[tail as usize].next = a; }
                    else { head = a; }
                    tail = a;
                }
            }
            hash = (hash * 65537 + result) % 1000000007;
        }
        hash
    })
}
