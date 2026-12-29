const std = @import("std");
// Keep safety failures fatal without linking a stack trace into the C driver.
pub const panic = std.debug.no_panic;

const SELECTOR = 0;
const MULT = 65537;

// Keys and the list sentinel fit in u16. Event ids never exceed 5,000,000.
const Key = u16;
const Handle = extern struct {
    key: Key = 0,
    id: u32 = 0,

    fn live(h: Handle, jobs: []const Job) bool {
        return h.id != 0 and jobs[h.key].id == h.id;
    }
};
const Job = extern struct {
    id: u32,
    prev: Key,
    next: Key,
    dependency: Handle,
};

comptime {
    if (@sizeOf(Job) != 16 or @sizeOf(Handle) != 8) @compileError("unexpected record size");
}

fn zeroed(comptime T: type, count: usize) []T {
    const ptr = std.c.calloc(count, @sizeOf(T)) orelse @trap();
    const data: [*]T = @ptrCast(@alignCast(ptr));
    return data[0..count];
}

fn detach(jobs: []Job, key: Key) void {
    const left = jobs[key].prev;
    const right = jobs[key].next;
    jobs[left].next = right;
    jobs[right].prev = left;
}

fn insertAfter(jobs: []Job, left: Key, key: Key) void {
    const right = jobs[left].next;
    jobs[key].prev = left;
    jobs[key].next = right;
    jobs[left].next = key;
    jobs[right].prev = key;
}

fn erase(jobs: []Job, key: Key) u32 {
    const id = jobs[key].id;
    if (id != 0) {
        detach(jobs, key);
        jobs[key].id = 0;
    }
    return id;
}

fn retryKey(a: Key, b: Key, width: Key) Key {
    const sum = switch (SELECTOR) {
        0 => return a,
        1 => return b,
        2 => a + b,
        3 => a + 1,
        else => @compileError("invalid SELECTOR"),
    };
    return if (sum < width) sum else sum - width;
}

export fn trial(n: usize, seed: usize, width: usize) usize {
    if (width == 0 or width > 4096 or n > 5000000 or seed >= 2147483647) @trap();
    const end: Key = @intCast(width);
    const jobs = zeroed(Job, width + 1);
    defer std.c.free(jobs.ptr);
    const marks = zeroed(Handle, width);
    defer std.c.free(marks.ptr);
    jobs[end].prev = end;
    jobs[end].next = end;

    var hash: usize = 0;
    var r = seed;
    for (0..n) |i| {
        r = (r * 48271 + 1) % 2147483647;
        const draw: u32 = @intCast(r);
        const a: Key = @intCast((draw >> 3) % end);
        const b: Key = @intCast((draw >> 16) % end);
        const op: u3 = @truncate(draw);
        var result: u32 = 0;
        switch (op) {
            0, 1 => if (op == 1 or jobs[a].id == 0) {
                if (op == 1) _ = erase(jobs, a);
                // Read the parent after erasure and before assigning the new id, even if a == b.
                const dep: Handle = if (op == 1) .{ .key = b, .id = jobs[b].id } else .{};
                result = @intCast(i + 1);
                jobs[a].dependency = dep;
                jobs[a].id = result;
                const front = op == 1 and i % 2 == 0;
                insertAfter(jobs, if (front) end else jobs[end].prev, a);
            },
            2 => result = erase(jobs, a),
            3 => {
                var k = jobs[end].next;
                while (k != end and jobs[k].dependency.live(jobs)) k = jobs[k].next;
                if (k != end) result = erase(jobs, k);
            },
            4 => {
                result = jobs[a].id;
                marks[b] = .{ .key = a, .id = result };
            },
            5 => {
                const h = marks[b];
                if (h.live(jobs)) result = erase(jobs, h.key);
                marks[b] = .{};
            },
            6 => {
                const k = retryKey(a, b, end);
                if (jobs[k].id != 0 and !jobs[k].dependency.live(jobs)) {
                    result = jobs[k].id;
                    if (jobs[k].next != end) {
                        detach(jobs, k);
                        insertAfter(jobs, jobs[end].prev, k);
                    }
                }
            },
            7 => {
                const h = marks[b];
                if (h.live(jobs) and !jobs[h.key].dependency.live(jobs)) result = h.id;
            },
        }
        hash = (hash * MULT + result) % 1000000007;
    }
    return hash;
}
