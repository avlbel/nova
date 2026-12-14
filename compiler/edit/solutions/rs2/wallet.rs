#[derive(Clone, Copy)]
// One prepaid wallet. All counters and amounts use unsigned units.
struct Wallet {
    balance: usize,
    ceiling: usize,
    spent: usize,
    credited: usize,
    refunded: usize,
    fees: usize,
    day_spent: usize,
    daily: usize,
    days: usize,
    high: usize,
    low: usize,
    accepted: usize,
    errors: usize,
    streak: usize,
    longest: usize,
    last: usize,
    frozen: usize,
    closed: usize,
    held: usize,
    ticket: usize,
    issued: usize,
    expires_at: usize,
    expirations: usize,
}

fn start(initial: usize) -> Wallet {
    return Wallet {
        balance: initial,
        ceiling: 10000,
        spent: 0,
        credited: 0,
        refunded: 0,
        fees: 0,
        day_spent: 0,
        daily: 500,
        days: 0,
        high: initial,
        low: initial,
        accepted: 0,
        errors: 0,
        streak: 0,
        longest: 0,
        last: 0,
        frozen: 0,
        closed: 0,
        held: 0,
        ticket: 0,
        issued: 0,
        expires_at: 0,
        expirations: 0
    };
}

fn reject(old: Wallet, code: usize) -> Wallet {
    let mut s = old;
    s.last = code;
    s.errors = s.errors + 1;
    s.streak = 0;
    return s;
}

fn accept(old: Wallet) -> Wallet {
    let mut s = old;
    s.last = 0;
    s.accepted = s.accepted + 1;
    s.streak = s.streak + 1;
    if s.streak > s.longest {
        s.longest = s.streak;
    }
    if s.balance > s.high {
        s.high = s.balance;
    }
    if s.balance < s.low {
        s.low = s.balance;
    }
    return s;
}

fn available(s: Wallet) -> usize {
    return s.balance - s.held;
}

fn allowance(s: Wallet) -> usize {
    if s.day_spent >= s.daily {
        return 0;
    }
    return s.daily - s.day_spent;
}

fn deposit(old: Wallet, amount: usize) -> Wallet {
    if amount == 0 {
        return reject(old, 2);
    }
    if amount > old.ceiling - old.balance {
        return reject(old, 3);
    }
    let mut s = old;
    s.balance = s.balance + amount;
    s.credited = s.credited + amount;
    return accept(s);
}

fn purchase(old: Wallet, amount: usize) -> Wallet {
    if old.frozen == 1 {
        return reject(old, 4);
    }
    if amount == 0 {
        return reject(old, 2);
    }
    if amount > available(old) {
        return reject(old, 5);
    }
    if amount > allowance(old) {
        return reject(old, 6);
    }
    let mut s = old;
    s.balance = s.balance - amount;
    s.spent = s.spent + amount;
    s.day_spent = s.day_spent + amount;
    return accept(s);
}

fn refund(old: Wallet, amount: usize) -> Wallet {
    if amount == 0 {
        return reject(old, 2);
    }
    if amount > old.spent - old.refunded {
        return reject(old, 7);
    }
    if amount > old.ceiling - old.balance {
        return reject(old, 3);
    }
    let mut s = old;
    s.balance = s.balance + amount;
    s.refunded = s.refunded + amount;
    return accept(s);
}

fn charge(old: Wallet, amount: usize) -> Wallet {
    if amount == 0 {
        return reject(old, 2);
    }
    if amount > available(old) {
        return reject(old, 5);
    }
    let mut s = old;
    s.balance = s.balance - amount;
    s.fees = s.fees + amount;
    return accept(s);
}

fn set_limit(old: Wallet, amount: usize) -> Wallet {
    if amount > 10000 {
        return reject(old, 8);
    }
    let mut s = old;
    s.daily = amount;
    return accept(s);
}

fn end_day(old: Wallet) -> Wallet {
    let mut s = old;
    s.day_spent = 0;
    s.days = s.days + 1;
    return accept(s);
}

fn toggle(old: Wallet) -> Wallet {
    let mut s = old;
    s.frozen = 1 - s.frozen;
    return accept(s);
}

fn close_wallet(old: Wallet) -> Wallet {
    if old.balance != 0 {
        return reject(old, 9);
    }
    let mut s = old;
    s.closed = 1;
    return accept(s);
}

fn reserve(old: Wallet, amount: usize) -> Wallet {
    if old.held != 0 {
        return reject(old, 11);
    }
    if old.frozen == 1 {
        return reject(old, 4);
    }
    if amount == 0 {
        return reject(old, 2);
    }
    if amount > available(old) {
        return reject(old, 5);
    }
    if amount > allowance(old) {
        return reject(old, 6);
    }
    let mut s = old;
    s.held = amount;
    s.issued = s.issued + 1;
    s.ticket = s.issued;
    // Count this reservation and three subsequent events.
    s.expires_at = s.accepted + s.errors + 4;
    return accept(s);
}

fn clear_hold(old: Wallet) -> Wallet {
    let mut s = old;
    s.held = 0;
    s.ticket = 0;
    s.expires_at = 0;
    return s;
}

fn capture(old: Wallet, ticket: usize) -> Wallet {
    if old.held == 0 || old.ticket != ticket {
        return reject(old, 12);
    }
    if old.frozen == 1 {
        return reject(old, 4);
    }
    if old.held > allowance(old) {
        return reject(old, 6);
    }
    return purchase(clear_hold(old), old.held);
}

fn release(old: Wallet, ticket: usize) -> Wallet {
    if old.held == 0 || old.ticket != ticket {
        return reject(old, 12);
    }
    return accept(clear_hold(old));
}

fn apply_event(old: Wallet, op: usize, amount: usize) -> Wallet {
    let mut old = old;
    if old.held != 0 && old.accepted + old.errors >= old.expires_at {
        old = clear_hold(old);
        old.expirations = old.expirations + 1;
    }
    if old.closed == 1 {
        return reject(old, 1);
    }
    if op == 0 {
        return deposit(old, amount);
    }
    if op == 1 {
        return purchase(old, amount);
    }
    if op == 2 {
        return refund(old, amount);
    }
    if op == 3 {
        return charge(old, amount);
    }
    if op == 4 {
        return set_limit(old, amount);
    }
    if op == 5 {
        return end_day(old);
    }
    if op == 6 {
        return toggle(old);
    }
    if op == 7 {
        return close_wallet(old);
    }
    if op == 8 {
        return reserve(old, amount);
    }
    if op == 9 {
        return capture(old, amount);
    }
    if op == 10 {
        return release(old, amount);
    }
    return reject(old, 10);
}

fn net_spending(s: Wallet) -> usize {
    return s.spent - s.refunded;
}

fn can_buy(s: Wallet) -> usize {
    if s.closed == 1 || s.frozen == 1 {
        return 0;
    }
    if available(s) < allowance(s) {
        return available(s);
    }
    return allowance(s);
}

fn consistent(s: Wallet, initial: usize) -> usize {
    if s.balance > s.ceiling || s.low > s.balance || s.high < s.balance {
        return 0;
    }
    if initial + s.credited != s.balance + net_spending(s) + s.fees {
        return 0;
    }
    return 1;
}

fn report(s: Wallet, metric: usize) -> usize {
    if metric == 0 {
        return s.balance;
    }
    if metric == 1 {
        return s.ceiling;
    }
    if metric == 2 {
        return s.spent;
    }
    if metric == 3 {
        return s.credited;
    }
    if metric == 4 {
        return s.refunded;
    }
    if metric == 5 {
        return s.fees;
    }
    if metric == 6 {
        return s.day_spent;
    }
    if metric == 7 {
        return s.daily;
    }
    if metric == 8 {
        return s.days;
    }
    if metric == 9 {
        return s.high;
    }
    if metric == 10 {
        return s.low;
    }
    if metric == 11 {
        return s.accepted;
    }
    if metric == 12 {
        return s.errors;
    }
    if metric == 13 {
        return s.streak;
    }
    if metric == 14 {
        return s.longest;
    }
    if metric == 15 {
        return s.last;
    }
    if metric == 16 {
        return s.frozen;
    }
    if metric == 17 {
        return s.closed;
    };
    if metric == 18 {
        return available(s);
    }
    if metric == 19 {
        return allowance(s);
    }
    if metric == 20 {
        return can_buy(s);
    }
    if metric == 21 {
        return net_spending(s);
    }
    if metric == 22 {
        return s.held;
    }
    if metric == 23 {
        return s.ticket;
    }
    if metric == 24 {
        return s.expirations;
    }
    return 0;
}

fn simulate(seed: usize, steps: usize, metric: usize) -> usize {
    let initial = seed % 1001;
    let mut state = start(initial);
    let mut i: usize = 0;
    let mut r = seed;
    while i < steps {
        r = (r * 48271 + 1) % 2147483647;
        let op = r % 8;
        let amount = r / 8 % 501;
        state = apply_event(state, op, amount);
        i = i + 1;
    }
    if metric == 99 {
        return consistent(state, initial);
    }
    return report(state, metric);
}
