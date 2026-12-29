const TTL = 3;
const DAILY = 500;

struct Wallet {
    balance: u64, ceiling: u64, spent: u64, credited: u64, refunded: u64, fees: u64,
    day_spent: u64, daily: u64, days: u64, high: u64, low: u64,
    accepted: u64, errors: u64, streak: u64, longest: u64, last: u64,
    frozen: u64, closed: u64, held: u64, ticket: u64, issued: u64, remaining: u64, expirations: u64
}

fn clear_hold(s: Wallet&) {
    s.held = 0;
    s.ticket = 0;
    s.remaining = 0;
}

fn allowance(s: const Wallet&) -> u64 {
    if s.day_spent >= s.daily { return 0; }
    return s.daily - s.day_spent;
}

fn spend(s: Wallet&, amount: u64) {
    s.balance -= amount;
    s.spent += amount;
    s.day_spent += amount;
}

// Zero indicates success. Error paths leave the post-tick state untouched.
fn dispatch(s: Wallet&, op: u64, amount: u64) -> u64 {
    if s.closed != 0 { return 1; }
    if op == 0 || op == 2 {
        if amount == 0 { return 2; }
        if op == 2 && amount > s.spent - s.refunded { return 7; }
        if amount > s.ceiling - s.balance { return 3; }
        s.balance += amount;
        if op == 0 { s.credited += amount; }
        else { s.refunded += amount; }
    } else if op == 1 || op == 8 {
        if op == 8 && s.ticket != 0 { return 11; }
        if s.frozen != 0 { return 4; }
        if amount == 0 { return 2; }
        if amount > s.balance - s.held { return 5; }
        if amount > allowance(s) { return 6; }
        if op == 1 {
            spend(s, amount);
        } else {
            s.held = amount;
            s.issued += 1;
            s.ticket = s.issued;
            s.remaining = TTL;
            if amount >= 100 { s.remaining += 2; }
        }
    } else if op == 3 {
        if amount == 0 { return 2; }
        if amount > s.balance - s.held { return 5; }
        s.balance -= amount;
        s.fees += amount;
    } else if op == 4 {
        if amount > s.ceiling { return 8; }
        s.daily = amount;
    } else if op == 5 {
        s.day_spent = 0;
        s.days += 1;
    } else if op == 6 {
        s.frozen = 1 - s.frozen;
    } else if op == 7 {
        if s.balance != 0 { return 9; }
        s.closed = 1;
    } else if op == 9 || op == 10 {
        if s.ticket == 0 || s.ticket != amount { return 12; }
        if op == 9 {
            if s.frozen != 0 { return 4; }
            if s.held > allowance(s) { return 6; }
            spend(s, s.held);
        }
        clear_hold(s);
    } else if op == 11 {
        if s.ticket == 0 { return 12; }
        if amount == 0 { return 2; }
        if amount > s.held { return 13; }
        if amount == s.held { clear_hold(s); }
        else { s.held -= amount; }
    } else {
        return 10;
    }
    return 0;
}

export fn wallet(initial: u64, ops: const u64[:], dst: u64[:]) {
    var s = Wallet { balance: initial, ceiling: 10000, daily: DAILY, high: initial, low: initial, .. };
    var i: i64 = 0;
    while i < ops.len {
        if s.ticket != 0 {
            if s.remaining == 0 {
                clear_hold(s);
                s.expirations += 1;
            } else {
                s.remaining -= 1;
            }
        }
        let code = dispatch(s, ops[i], ops[i + 1]);
        s.last = code;
        if code != 0 {
            s.errors += 1;
            s.streak = 0;
        } else {
            s.accepted += 1;
            s.streak += 1;
            if s.streak > s.longest { s.longest = s.streak; }
            if s.balance > s.high { s.high = s.balance; }
            if s.balance < s.low { s.low = s.balance; }
        }
        i += 2;
    }
    var field: i64 = 0;
    const for <Name, A> in fields<Wallet> {
        dst[field] = s.A;
        field += 1;
    }
}

fn main() {}
