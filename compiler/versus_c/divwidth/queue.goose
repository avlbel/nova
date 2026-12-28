struct Ticket { key: u32, id: u32 }
struct Job { id: u32, dep: Ticket, prev: u32, next: u32 }

export fn queue(n: u64, seed: u64, w: u64) -> u64 {
    var jobs: Job[>..] = [];
    var marks: Ticket[>..] = [];
    for j in w {
        jobs.push(Job { .. });
        marks.push(Ticket { .. });
    }
    let nil: u32 = 4294967295;
    var head = nil;
    var tail = nil;
    var r = seed;
    var hash: u64 = 0;
    for i in n {
        r = (r * 48271 + 1) % 2147483647;
        let op = r % 8;
        var a = ((r >> 3) % w) as! u32;
        let b = ((r >> 16) % w) as! u32;
        var result: u64 = 0;
        if op == 3 {
            a = head;
            while a != nil {
                let dep = jobs[a].dep;
                if dep.id == 0 || jobs[dep.key].id != dep.id { break; }
                a = jobs[a].next;
            }
        } else if op == 4 {
            marks[b] = Ticket { a, jobs[a].id };
        } else if op == 5 || op == 7 {
            let t = marks[b];
            a = nil;
            if t.id != 0 && jobs[t.key].id == t.id { a = t.key; }
            if op == 5 { marks[b] = Ticket { .. }; }
        }
        if a != nil && jobs[a].id != 0 && op != 0 {
            let job = jobs[a];
            result = job.id;
            if op == 1 || op == 2 || op == 3 || op == 5 {
                if job.prev != nil { jobs[job.prev].next = job.next; }
                else { head = job.next; }
                if job.next != nil { jobs[job.next].prev = job.prev; }
                else { tail = job.prev; }
                jobs[a].id = 0;
            }
        }
        if op == 1 || (op == 0 && jobs[a].id == 0) {
            var dep = Ticket { .. };
            if op == 1 { dep = Ticket { b, jobs[b].id }; }
            result = i + 1;
            if op == 1 && i % 2 == 0 {
                jobs[a] = Job { result as! u32, dep, nil, head };
                if head != nil { jobs[head].prev = a; }
                else { tail = a; }
                head = a;
            } else {
                jobs[a] = Job { result as! u32, dep, tail, nil };
                if tail != nil { jobs[tail].next = a; }
                else { head = a; }
                tail = a;
            }
        }
        hash = (hash * 65537 + result) % 1000000007;
    }
    return hash;
}

fn main() {}
