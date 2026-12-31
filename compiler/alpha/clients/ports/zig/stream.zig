// Trap on safety failures without pulling a stack-trace runtime into the C host.
pub const panic = @import("std").debug.no_panic;

// One instance per task. The driver owns the three buffers for each call.
// Persistent words begin at zero. A zero-length input means clean EOF.
const task = 1;

fn decimal(out: []u8, value: u64) usize {
    var digits: [20]u8 = undefined;
    var at: usize = digits.len;
    var x = value;
    while (true) {
        at -= 1;
        digits[at] = '0' + @as(u8, @intCast(x % 10));
        x /= 10;
        if (x == 0) break;
    }
    const n = digits.len - at;
    @memcpy(out[0..n], digits[at..]);
    return n;
}

fn spaces(state: *[8]u64, input: []const u8, out: []u8) usize {
    var prev = state[0] != 0;
    var n: usize = 0;
    for (input) |c| {
        const blank = c == ' ' or c == '\t';
        if (blank and prev) continue;
        out[n] = if (blank) ' ' else c;
        n += 1;
        prev = blank;
    }
    state[0] = @intFromBool(prev);
    return n;
}

fn unescape(state: *[8]u64, input: []const u8, out: []u8) usize {
    var pending = state[0] != 0;
    var n: usize = 0;
    for (input) |c| {
        if (pending) {
            pending = false;
            const decoded: u8 = switch (c) {
                'n' => '\n',
                't' => '\t',
                '\\' => '\\',
                else => blk: {
                    out[n] = '\\';
                    n += 1;
                    break :blk c;
                },
            };
            out[n] = decoded;
        } else if (c == '\\') {
            pending = true;
            continue;
        } else {
            out[n] = c;
        }
        n += 1;
    }
    state[0] = @intFromBool(pending);
    return n;
}

fn equalPairs(state: *[8]u64, input: []const u8) void {
    var count = state[0];
    if (state[2] != 0 and state[1] == input[0]) count += 1;
    for (input[1..], 0..) |c, i| count += @intFromBool(c == input[i]);
    state[0] = count;
    state[1] = input[input.len - 1];
    state[2] = 1;
}

fn wc(state: *[8]u64, input: []const u8) void {
    var lines = state[0];
    var words = state[1];
    var inside = state[3] != 0;
    for (input) |c| {
        lines += @intFromBool(c == '\n');
        const space = c == ' ' or (c >= 9 and c <= 13);
        words += @intFromBool(!inside and !space);
        inside = !space;
    }
    state[0] = lines;
    state[1] = words;
    state[2] += input.len;
    state[3] = @intFromBool(inside);
}

fn crlf(state: *[8]u64, input: []const u8, out: []u8) usize {
    var pending = state[0] != 0;
    var n: usize = 0;
    for (input) |c| {
        if (pending and c != '\n') {
            out[n] = '\r';
            n += 1;
        }
        pending = c == '\r';
        if (!pending) {
            out[n] = c;
            n += 1;
        }
    }
    state[0] = @intFromBool(pending);
    return n;
}

fn finish(state: *const [8]u64, out: []u8) usize {
    switch (task) {
        1 => return 0,
        2, 5 => {
            if (state[0] == 0) return 0;
            out[0] = if (task == 2) '\\' else '\r';
            return 1;
        },
        3, 4 => {
            var n = decimal(out, state[0]);
            if (task == 4) {
                for (state[1..3]) |value| {
                    out[n] = ' ';
                    n += 1;
                    n += decimal(out[n..], value);
                }
            }
            out[n] = '\n';
            return n + 1;
        },
        else => @compileError("invalid task"),
    }
}

export fn process(state: *[8]u64, src: [*]const u8, len: usize, dst: [*]u8) usize {
    const input = src[0..len];
    const out = dst[0..8192];
    if (len == 0) return finish(state, out);
    switch (task) {
        1 => return spaces(state, input, out),
        2 => return unescape(state, input, out),
        3 => equalPairs(state, input),
        4 => wc(state, input),
        5 => return crlf(state, input, out),
        else => @compileError("invalid task"),
    }
    return 0;
}
