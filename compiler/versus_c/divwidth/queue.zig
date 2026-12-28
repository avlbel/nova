const Ticket = extern struct { key: u32, version: u32 };
const Row = extern struct { id: u32, dep: Ticket, prev: u32, next: u32 };
const nil: u32 = 0xffffffff;
const none = Ticket{ .key = 0, .version = 0 };

comptime {
    if (@sizeOf(Row) != 20 or @sizeOf(Ticket) != 8) @compileError("unexpected ABI");
}

fn ticket(p: []const Row, k: u32) Ticket {
    return .{ .key = k, .version = p[k].id };
}

fn valid(p: []const Row, h: Ticket) bool {
    return h.key < p.len and h.version != 0 and p[h.key].id == h.version;
}

// Input checks and fresh, zeroed storage are provided by the shared C harness.
export fn fn_width(n: usize, seed: usize, buf: [*]Row, w: usize, marks: [*]Ticket, count: usize) usize {
    const p = buf[0..w];
    const saved = marks[0..count];
    var head = nil;
    var tail = nil;
    var hash: usize = 0;
    var r = seed;
    for (0..n) |i| {
        r = (r * 48271 + 1) % 2147483647;
        const op = r % 8;
        var a: u32 = @intCast((r >> 3) % w);
        const b: u32 = @intCast((r >> 16) % w);
        var result: usize = 0;
        if (op == 3) {
            a = head;
            while (a != nil and valid(p, p[a].dep)) a = p[a].next;
        } else if (op == 4) {
            saved[b] = ticket(p, a);
        } else if (op == 5 or op == 7) {
            a = if (valid(p, saved[b])) saved[b].key else nil;
            if (op == 5) saved[b] = none;
        }
        if (a != nil and p[a].id != 0 and op != 0) {
            const job = &p[a];
            result = job.id;
            if (op == 1 or op == 2 or op == 3 or op == 5) {
                if (job.prev != nil) p[job.prev].next = job.next else head = job.next;
                if (job.next != nil) p[job.next].prev = job.prev else tail = job.prev;
                job.id = 0;
            }
        }
        if (op == 1 or (op == 0 and p[a].id == 0)) {
            const job = &p[a];
            job.dep = if (op == 1) ticket(p, b) else none;
            result = i + 1;
            job.id = @intCast(result);
            if (op == 1 and i % 2 == 0) {
                job.prev = nil;
                job.next = head;
                if (head != nil) p[head].prev = a else tail = a;
                head = a;
            } else {
                job.next = nil;
                job.prev = tail;
                if (tail != nil) p[tail].next = a else head = a;
                tail = a;
            }
        }
        hash = (hash * 65537 + result) % 1000000007;
    }
    return hash;
}
