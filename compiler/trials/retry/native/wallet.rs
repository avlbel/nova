// P3. Правила из edit/solutions/nova1/wallet.nova. Обновляем Wallet на месте.
#[derive(Default)]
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
    remaining: usize,
    expirations: usize,
}

fn start(initial: usize) -> Wallet {
    Wallet {
        balance: initial,
        ceiling: 10000,
        daily: DAILY,
        high: initial,
        low: initial,
        ..Wallet::default()
    }
}

impl Wallet {
    fn reject(&mut self, code: usize) {
        self.last = code;
        self.errors += 1;
        self.streak = 0;
    }

    fn accept(&mut self) {
        self.last = 0;
        self.accepted += 1;
        self.streak += 1;
        self.longest = self.longest.max(self.streak);
        self.high = self.high.max(self.balance);
        self.low = self.low.min(self.balance);
    }

    fn clear_hold(&mut self) {
        self.held = 0;
        self.ticket = 0;
        self.remaining = 0;
    }

    fn allowance(&self) -> usize {
        self.daily.saturating_sub(self.day_spent)
    }

    fn spend(&mut self, amount: usize) {
        self.balance -= amount;
        self.spent += amount;
        self.day_spent += amount;
    }
}

fn event(s: &mut Wallet, op: usize, amount: usize) {
    if s.ticket != 0 {
        if s.remaining == 0 {
            s.clear_hold();
            s.expirations += 1;
        } else {
            s.remaining -= 1;
        }
    }
    if s.closed != 0 {
        return s.reject(1);
    }
    match op {
        0 | 2 => {
            if amount == 0 {
                return s.reject(2);
            }
            if op == 2 && amount > s.spent - s.refunded {
                return s.reject(7);
            }
            if amount > s.ceiling - s.balance {
                return s.reject(3);
            }
            s.balance += amount;
            if op == 0 {
                s.credited += amount;
            } else {
                s.refunded += amount;
            }
        }
        1 | 3 | 8 => {
            if op == 8 && s.ticket != 0 {
                return s.reject(11);
            }
            if op != 3 && s.frozen != 0 {
                return s.reject(4);
            }
            if amount == 0 {
                return s.reject(2);
            }
            if amount > s.balance - s.held {
                return s.reject(5);
            }
            if op != 3 && amount > s.allowance() {
                return s.reject(6);
            }
            if op == 8 {
                s.held = amount;
                s.issued += 1;
                s.ticket = s.issued;
                s.remaining = TTL + if amount >= 100 { 2 } else { 0 };
            } else if op == 3 {
                s.balance -= amount;
                s.fees += amount;
            } else {
                s.spend(amount);
            }
        }
        4 => {
            if amount > 10000 {
                return s.reject(8);
            }
            s.daily = amount;
        }
        5 => {
            s.day_spent = 0;
            s.days += 1;
        }
        6 => s.frozen ^= 1,
        7 => {
            if s.balance != 0 {
                return s.reject(9);
            }
            s.closed = 1;
        }
        9 | 10 => {
            if s.ticket == 0 || amount != s.ticket {
                return s.reject(12);
            }
            if op == 9 {
                if s.frozen != 0 {
                    return s.reject(4);
                }
                if s.held > s.allowance() {
                    return s.reject(6);
                }
                s.spend(s.held);
            }
            s.clear_hold();
        }
        11 => {
            if s.ticket == 0 {
                return s.reject(12);
            }
            if amount == 0 {
                return s.reject(2);
            }
            if amount > s.held {
                return s.reject(13);
            }
            s.held -= amount;
            if s.held == 0 {
                s.clear_hold();
            }
        }
        _ => return s.reject(10),
    }
    s.accept();
}
