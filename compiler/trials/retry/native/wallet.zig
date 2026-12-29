const std = @import("std");
// Keep safety failures fatal without linking a stack trace into the C driver.
pub const panic = std.debug.no_panic;

const TTL = 3;
const DAILY = 500;

// Export fields in declaration order, independent of the in-memory layout.
const Wallet = struct {
    balance: usize,
    ceiling: usize = 10000,
    spent: usize = 0,
    credited: usize = 0,
    refunded: usize = 0,
    fees: usize = 0,
    day_spent: usize = 0,
    daily: usize = DAILY,
    days: usize = 0,
    high: usize,
    low: usize,
    accepted: usize = 0,
    errors: usize = 0,
    streak: usize = 0,
    longest: usize = 0,
    last: usize = 0,
    frozen: usize = 0,
    closed: usize = 0,
    held: usize = 0,
    ticket: usize = 0,
    issued: usize = 0,
    remaining: usize = 0,
    expirations: usize = 0,

    fn clearHold(s: *Wallet) void {
        s.held = 0;
        s.ticket = 0;
        s.remaining = 0;
    }

    fn allowance(s: *const Wallet) usize {
        return s.daily -| s.day_spent;
    }

    fn spend(s: *Wallet, amount: usize) void {
        s.balance -= amount;
        s.spent += amount;
        s.day_spent += amount;
    }

    inline fn dispatch(s: *Wallet, op: usize, amount: usize) usize {
        if (s.closed != 0) return 1;
        switch (op) {
            0, 2 => {
                if (amount == 0) return 2;
                if (op == 2 and amount > s.spent - s.refunded) return 7;
                if (amount > s.ceiling - s.balance) return 3;
                s.balance += amount;
                if (op == 0) s.credited += amount else s.refunded += amount;
            },
            1, 8 => {
                if (op == 8 and s.ticket != 0) return 11;
                if (s.frozen != 0) return 4;
                if (amount == 0) return 2;
                if (amount > s.balance - s.held) return 5;
                if (amount > s.allowance()) return 6;
                if (op == 1) {
                    s.spend(amount);
                } else {
                    s.held = amount;
                    s.issued += 1;
                    s.ticket = s.issued;
                    s.remaining = if (amount >= 100) TTL + 2 else TTL;
                }
            },
            3 => {
                if (amount == 0) return 2;
                if (amount > s.balance - s.held) return 5;
                s.balance -= amount;
                s.fees += amount;
            },
            4 => {
                if (amount > 10000) return 8;
                s.daily = amount;
            },
            5 => {
                s.day_spent = 0;
                s.days += 1;
            },
            6 => s.frozen ^= 1,
            7 => {
                if (s.balance != 0) return 9;
                s.closed = 1;
            },
            9, 10 => {
                if (s.ticket == 0 or s.ticket != amount) return 12;
                if (op == 9) {
                    if (s.frozen != 0) return 4;
                    if (s.held > s.allowance()) return 6;
                    // A live ticket guarantees 0 < held <= balance.
                    s.spend(s.held);
                }
                s.clearHold();
            },
            11 => {
                if (s.ticket == 0) return 12;
                if (amount == 0) return 2;
                if (amount > s.held) return 13;
                s.held -= amount;
                if (s.held == 0) s.clearHold();
            },
            else => return 10,
        }
        return 0;
    }

    fn event(s: *Wallet, op: usize, amount: usize) void {
        // The event decrementing remaining to zero can still use the ticket.
        if (s.ticket != 0) {
            if (s.remaining == 0) {
                s.clearHold();
                s.expirations += 1;
            } else {
                s.remaining -= 1;
            }
        }
        s.last = s.dispatch(op, amount);
        if (s.last != 0) {
            s.errors += 1;
            s.streak = 0;
            return;
        }
        s.accepted += 1;
        s.streak += 1;
        s.longest = @max(s.longest, s.streak);
        s.high = @max(s.high, s.balance);
        s.low = @min(s.low, s.balance);
    }
};

export fn trial(initial: usize, count: usize, ops: ?[*]const usize, out: [*]usize) void {
    var wallet = Wallet{ .balance = initial, .high = initial, .low = initial };
    for (0..count) |i| wallet.event(ops.?[2 * i], ops.?[2 * i + 1]);
    const fields = @typeInfo(Wallet).@"struct".field_names;
    if (fields.len != 23) @compileError("unexpected number of wallet fields");
    inline for (fields, 0..) |name, i| out[i] = @field(wallet, name);
}
