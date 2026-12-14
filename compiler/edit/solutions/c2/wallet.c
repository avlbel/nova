#include <stddef.h>

// One prepaid wallet. All counters and amounts use unsigned units.
typedef struct {
    size_t balance;
    size_t ceiling;
    size_t spent;
    size_t credited;
    size_t refunded;
    size_t fees;
    size_t day_spent;
    size_t daily;
    size_t days;
    size_t high;
    size_t low;
    size_t accepted;
    size_t errors;
    size_t streak;
    size_t longest;
    size_t last;
    size_t frozen;
    size_t closed;
    size_t held;
    size_t ticket;
    size_t reservations;
    size_t events_left;
    size_t expirations;
} Wallet;

Wallet start(size_t initial) {
    return (Wallet){
        .balance = initial,
        .ceiling = 10000,
        .spent = 0,
        .credited = 0,
        .refunded = 0,
        .fees = 0,
        .day_spent = 0,
        .daily = 500,
        .days = 0,
        .high = initial,
        .low = initial,
        .accepted = 0,
        .errors = 0,
        .streak = 0,
        .longest = 0,
        .last = 0,
        .frozen = 0,
        .closed = 0,
        .held = 0,
        .ticket = 0,
        .reservations = 0,
        .events_left = 0,
        .expirations = 0
    };
}

Wallet reject(Wallet old, size_t code) {
    Wallet s = old;
    s.last = code;
    s.errors = s.errors + 1;
    s.streak = 0;
    return s;
}

Wallet accept(Wallet old) {
    Wallet s = old;
    s.last = 0;
    s.accepted = s.accepted + 1;
    s.streak = s.streak + 1;
    if (s.streak > s.longest) {
        s.longest = s.streak;
    }
    if (s.balance > s.high) {
        s.high = s.balance;
    }
    if (s.balance < s.low) {
        s.low = s.balance;
    }
    return s;
}

size_t available(Wallet s) {
    return s.balance - s.held;
}

size_t allowance(Wallet s) {
    if (s.day_spent >= s.daily) {
        return 0;
    }
    return s.daily - s.day_spent;
}

Wallet deposit(Wallet old, size_t amount) {
    if (amount == 0) {
        return reject(old, 2);
    }
    if (amount > old.ceiling - old.balance) {
        return reject(old, 3);
    }
    Wallet s = old;
    s.balance = s.balance + amount;
    s.credited = s.credited + amount;
    return accept(s);
}

Wallet spend(Wallet s, size_t amount) {
    s.balance = s.balance - amount;
    s.spent = s.spent + amount;
    s.day_spent = s.day_spent + amount;
    return accept(s);
}

Wallet purchase(Wallet old, size_t amount) {
    if (old.frozen == 1) {
        return reject(old, 4);
    }
    if (amount == 0) {
        return reject(old, 2);
    }
    if (amount > available(old)) {
        return reject(old, 5);
    }
    if (amount > allowance(old)) {
        return reject(old, 6);
    }
    return spend(old, amount);
}

Wallet refund(Wallet old, size_t amount) {
    if (amount == 0) {
        return reject(old, 2);
    }
    if (amount > old.spent - old.refunded) {
        return reject(old, 7);
    }
    if (amount > old.ceiling - old.balance) {
        return reject(old, 3);
    }
    Wallet s = old;
    s.balance = s.balance + amount;
    s.refunded = s.refunded + amount;
    return accept(s);
}

Wallet charge(Wallet old, size_t amount) {
    if (amount == 0) {
        return reject(old, 2);
    }
    if (amount > available(old)) {
        return reject(old, 5);
    }
    Wallet s = old;
    s.balance = s.balance - amount;
    s.fees = s.fees + amount;
    return accept(s);
}

Wallet set_limit(Wallet old, size_t amount) {
    if (amount > 10000) {
        return reject(old, 8);
    }
    Wallet s = old;
    s.daily = amount;
    return accept(s);
}

Wallet end_day(Wallet old) {
    Wallet s = old;
    s.day_spent = 0;
    s.days = s.days + 1;
    return accept(s);
}

Wallet toggle(Wallet old) {
    Wallet s = old;
    s.frozen = 1 - s.frozen;
    return accept(s);
}

Wallet close_wallet(Wallet old) {
    if (old.balance != 0) {
        return reject(old, 9);
    }
    Wallet s = old;
    s.closed = 1;
    return accept(s);
}

Wallet reserve(Wallet old, size_t amount) {
    if (old.ticket != 0) {
        return reject(old, 11);
    }
    if (old.frozen == 1) {
        return reject(old, 4);
    }
    if (amount == 0) {
        return reject(old, 2);
    }
    if (amount > available(old)) {
        return reject(old, 5);
    }
    if (amount > allowance(old)) {
        return reject(old, 6);
    }
    Wallet s = old;
    s.reservations = s.reservations + 1;
    s.ticket = s.reservations;
    s.held = amount;
    s.events_left = 3;
    return accept(s);
}

Wallet clear_hold(Wallet s) {
    s.ticket = 0;
    s.held = 0;
    s.events_left = 0;
    return s;
}

Wallet capture(Wallet old, size_t ticket) {
    if (old.ticket == 0 || old.ticket != ticket) {
        return reject(old, 12);
    }
    if (old.frozen == 1) {
        return reject(old, 4);
    }
    if (old.held > allowance(old)) {
        return reject(old, 6);
    }
    return spend(clear_hold(old), old.held);
}

Wallet release(Wallet old, size_t ticket) {
    if (old.ticket == 0 || old.ticket != ticket) {
        return reject(old, 12);
    }
    return accept(clear_hold(old));
}

Wallet apply_event(Wallet old, size_t op, size_t amount) {
    if (old.ticket != 0) {
        if (old.events_left == 0) {
            old = clear_hold(old);
            old.expirations = old.expirations + 1;
        } else {
            old.events_left = old.events_left - 1;
        }
    }
    if (old.closed == 1) {
        return reject(old, 1);
    }
    if (op == 0) {
        return deposit(old, amount);
    }
    if (op == 1) {
        return purchase(old, amount);
    }
    if (op == 2) {
        return refund(old, amount);
    }
    if (op == 3) {
        return charge(old, amount);
    }
    if (op == 4) {
        return set_limit(old, amount);
    }
    if (op == 5) {
        return end_day(old);
    }
    if (op == 6) {
        return toggle(old);
    }
    if (op == 7) {
        return close_wallet(old);
    }
    if (op == 8) {
        return reserve(old, amount);
    }
    if (op == 9) {
        return capture(old, amount);
    }
    if (op == 10) {
        return release(old, amount);
    }
    return reject(old, 10);
}

size_t net_spending(Wallet s) {
    return s.spent - s.refunded;
}

size_t can_buy(Wallet s) {
    if (s.closed == 1 || s.frozen == 1) {
        return 0;
    }
    if (available(s) < allowance(s)) {
        return available(s);
    }
    return allowance(s);
}

size_t consistent(Wallet s, size_t initial) {
    if (s.balance > s.ceiling || s.low > s.balance || s.high < s.balance) {
        return 0;
    }
    if (initial + s.credited != s.balance + net_spending(s) + s.fees) {
        return 0;
    }
    return 1;
}

size_t report(Wallet s, size_t metric) {
    if (metric == 0) {
        return s.balance;
    }
    if (metric == 1) {
        return s.ceiling;
    }
    if (metric == 2) {
        return s.spent;
    }
    if (metric == 3) {
        return s.credited;
    }
    if (metric == 4) {
        return s.refunded;
    }
    if (metric == 5) {
        return s.fees;
    }
    if (metric == 6) {
        return s.day_spent;
    }
    if (metric == 7) {
        return s.daily;
    }
    if (metric == 8) {
        return s.days;
    }
    if (metric == 9) {
        return s.high;
    }
    if (metric == 10) {
        return s.low;
    }
    if (metric == 11) {
        return s.accepted;
    }
    if (metric == 12) {
        return s.errors;
    }
    if (metric == 13) {
        return s.streak;
    }
    if (metric == 14) {
        return s.longest;
    }
    if (metric == 15) {
        return s.last;
    }
    if (metric == 16) {
        return s.frozen;
    }
    if (metric == 17) {
        return s.closed;
    };
    if (metric == 18) {
        return available(s);
    }
    if (metric == 19) {
        return allowance(s);
    }
    if (metric == 20) {
        return can_buy(s);
    }
    if (metric == 21) {
        return net_spending(s);
    }
    if (metric == 22) {
        return s.held;
    }
    if (metric == 23) {
        return s.ticket;
    }
    if (metric == 24) {
        return s.expirations;
    }
    return 0;
}

size_t simulate(size_t seed, size_t steps, size_t metric) {
    size_t initial = seed % 1001;
    Wallet state = start(initial);
    size_t i = 0;
    size_t r = seed;
    while (i < steps) {
        r = (r * 48271 + 1) % 2147483647;
        size_t op = r % 8;
        size_t amount = r / 8 % 501;
        state = apply_event(state, op, amount);
        i = i + 1;
    }
    if (metric == 99) {
        return consistent(state, initial);
    }
    return report(state, metric);
}
