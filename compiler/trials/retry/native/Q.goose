const SELECTOR = 0;
const MULT = 65537;

struct Ticket { slot: u16, pad 2, id: u32 }
struct Job { id: u32, prev: u16, next: u16, parent: Ticket }

fn ready(jobs: const Job[:], at: u16) -> bool {
    let dep = jobs[at].parent;
    return dep.id == 0 || jobs[dep.slot].id != dep.id;
}

fn unlink_job(jobs: Job[:], at: u16) {
    let left = jobs[at].prev;
    let right = jobs[at].next;
    jobs[left].next = right;
    jobs[right].prev = left;
}

fn link_before(jobs: Job[:], at: u16, right: u16) {
    let left = jobs[right].prev;
    jobs[at].prev = left;
    jobs[at].next = right;
    jobs[left].next = at;
    jobs[right].prev = at;
}

export fn queue(n: u64, seed: u64, width: u64) -> u64 {
    // 1 <= width <= 4096, fresh IDs <= 5,000,000; all r fit u32 after reduction.
    assert(width >= 1 && width <= 4096 && n <= 5000000 && seed < 2147483647);
    let span = width as u32;
    // Slot k+1 owns key k, slot 0 holds the head and tail links.
    var jobs: Job[>..] = [];
    var marks: Ticket[>..] = [];
    jobs.resize(width + 1, Job { .. });
    marks.resize(width, Ticket { .. });
    var r = seed;
    var hash: u64 = 0;
    let steps = n as u32;
    for i in steps {
        r = (r * 48271 + 1) % 2147483647;
        let op = r % 8;
        let a = ((r as u32) / 8 % span) as u16;
        let b = ((r as u32) / 65536 % span) as u16;
        let at = a + 1;
        var result: u32 = 0;
        var victim: u16 = 0;
        if op == 1 || op == 2 {
            if jobs[at].id != 0 { victim = at; }
        } else if op == 3 {
            victim = jobs[0].next;
            while victim != 0 && !ready(jobs, victim) {
                victim = jobs[victim].next;
            }
        } else if op == 4 {
            result = jobs[at].id;
            marks[b] = Ticket { at, result };
        } else if op == 5 || op == 7 {
            let mark = marks[b];
            if mark.id != 0 && jobs[mark.slot].id == mark.id {
                if op == 5 { victim = mark.slot; }
                else if ready(jobs, mark.slot) { result = mark.id; }
            }
            if op == 5 { marks[b] = Ticket { .. }; }
        } else if op == 6 {
            var key = a;
            const if SELECTOR == 1 { key = b; }
            else const if SELECTOR == 2 { key = a + b; }
            else const if SELECTOR == 3 { key = a + 1; }
            // The sum is below twice the width, so at most one subtraction.
            if key >= span { key -= span as u16; }
            let slot = key + 1;
            if jobs[slot].id != 0 && ready(jobs, slot) {
                result = jobs[slot].id;
                if jobs[slot].next != 0 {
                    unlink_job(jobs, slot);
                    link_before(jobs, slot, 0);
                }
            }
        }
        if victim != 0 {
            result = jobs[victim].id;
            unlink_job(jobs, victim);
            jobs[victim].id = 0;
        }
        if op == 1 || (op == 0 && jobs[at].id == 0) {
            var dep = Ticket { .. };
            var right: u16 = 0;
            if op == 1 {
                let parent = b + 1;
                dep = Ticket { parent, jobs[parent].id };
                if i % 2 == 0 { right = jobs[0].next; }
            }
            result = i + 1;
            jobs[at].id = result;
            jobs[at].parent = dep;
            link_before(jobs, at, right);
        }
        hash = (hash * MULT + result) % 1000000007;
    }
    return hash;
}

fn main() {}
