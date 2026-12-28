const Ticket = extern struct { key: u32, version: u32 };
const Row = extern struct { id: u32, x: u16, energy: u16, leader: Ticket };

comptime {
    if (@sizeOf(Row) != 16 or @sizeOf(Ticket) != 8) @compileError("unexpected ABI");
}

fn ticket(p: []const Row, k: u32) Ticket {
    return .{ .key = k, .version = p[k].id };
}

fn valid(p: []const Row, h: Ticket) bool {
    return h.key < p.len and h.version != 0 and p[h.key].id == h.version;
}

// Input checks and fresh, zeroed storage are provided by the shared C harness.
export fn fn_width(n: usize, seed: usize, buf: [*]Row, w: usize) usize {
    const p = buf[0..w];
    var hash: usize = 0;
    var r = seed;
    for (0..n) |i| {
        r = (r * 48271 + 1) % 2147483647;
        const a: u32 = @intCast(r % w);
        const b: u32 = @intCast((r >> 15) % w);
        const actor = &p[a];
        var score: usize = 0;
        if (actor.id != 0) {
            var step: u16 = 1;
            if (valid(p, actor.leader)) {
                step = p[actor.leader.key].energy % 5 + 2;
            } else {
                actor.leader = ticket(p, b);
            }
            actor.x = (actor.x + step) % 4096;
            score = @as(usize, actor.id) + actor.x + actor.energy * 4096;
            actor.energy -= 1;
            if (actor.energy == 0) actor.id = 0;
        } else {
            // b may alias a. Read the old id before initializing any fields.
            const guide = ticket(p, b);
            actor.* = .{
                .id = @intCast(i + 1),
                .x = @intCast(b % 4096),
                .energy = 7,
                .leader = guide,
            };
        }
        hash = (hash * 65537 + score) % 1000000007;
    }
    return hash;
}
