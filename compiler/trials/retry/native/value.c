#include <stddef.h>

typedef struct {
    size_t balance, ceiling, spent, credited, refunded, fees;
    size_t day_spent, daily, days, high, low;
    size_t accepted, errors, streak, longest, last, frozen, closed;
    size_t held, ticket, issued, remaining, expirations;
} Wallet;

static inline Wallet start(size_t initial) {
    return (Wallet){
        .balance = initial, .ceiling = 10000, .daily = DAILY,
        .high = initial, .low = initial
    };
}

static inline Wallet wallet_reject(Wallet s, size_t code) {
    s.last = code;
    ++s.errors;
    s.streak = 0;
    return s;
}

static inline Wallet wallet_clear(Wallet s) {
    s.held = s.ticket = s.remaining = 0;
    return s;
}

static inline Wallet wallet_spend(Wallet s, size_t amount) {
    s.balance -= amount;
    s.day_spent += amount;
    s.spent += amount;
    return s;
}

static inline Wallet wallet_next(Wallet s, size_t op, size_t amount) {
    if (s.ticket) {
        if (s.remaining == 0) {
            s = wallet_clear(s);
            ++s.expirations;
        } else {
            --s.remaining;
        }
    }
    if (s.closed == 1) return wallet_reject(s, 1);

    size_t left = s.day_spent < s.daily ? s.daily - s.day_spent : 0;
    switch (op) {
    case 0:
        if (!amount) return wallet_reject(s, 2);
        if (amount > s.ceiling - s.balance) return wallet_reject(s, 3);
        s.balance += amount;
        s.credited += amount;
        break;
    case 1:
    case 8:
        if (op == 8 && s.ticket) return wallet_reject(s, 11);
        if (s.frozen == 1) return wallet_reject(s, 4);
        if (!amount) return wallet_reject(s, 2);
        if (amount > s.balance - s.held) return wallet_reject(s, 5);
        if (amount > left) return wallet_reject(s, 6);
        if (op == 8) {
            s.held = amount;
            s.ticket = ++s.issued;
            s.remaining = TTL + (amount >= 100 ? 2u : 0u);
        } else {
            s = wallet_spend(s, amount);
        }
        break;
    case 2:
        if (!amount) return wallet_reject(s, 2);
        if (amount > s.spent - s.refunded) return wallet_reject(s, 7);
        if (amount > s.ceiling - s.balance) return wallet_reject(s, 3);
        s.balance += amount;
        s.refunded += amount;
        break;
    case 3:
        if (!amount) return wallet_reject(s, 2);
        if (amount > s.balance - s.held) return wallet_reject(s, 5);
        s.balance -= amount;
        s.fees += amount;
        break;
    case 4:
        if (amount > 10000) return wallet_reject(s, 8);
        s.daily = amount;
        break;
    case 5:
        s.day_spent = 0;
        ++s.days;
        break;
    case 6:
        s.frozen = 1 - s.frozen;
        break;
    case 7:
        if (s.balance) return wallet_reject(s, 9);
        s.closed = 1;
        break;
    case 9:
    case 10:
        if (!s.ticket || s.ticket != amount) return wallet_reject(s, 12);
        if (op == 10) {
            s = wallet_clear(s);
            break;
        }
        if (s.frozen == 1) return wallet_reject(s, 4);
        if (s.held > left) return wallet_reject(s, 6);
        amount = s.held;
        s = wallet_clear(s);
        if (!amount) return wallet_reject(s, 2);
        if (amount > s.balance) return wallet_reject(s, 5);
        s = wallet_spend(s, amount);
        break;
    case 11:
        if (!s.ticket) return wallet_reject(s, 12);
        if (!amount) return wallet_reject(s, 2);
        if (amount > s.held) return wallet_reject(s, 13);
        if (amount == s.held) s = wallet_clear(s);
        else s.held -= amount;
        break;
    default:
        return wallet_reject(s, 10);
    }

    s.last = 0;
    ++s.accepted;
    ++s.streak;
    if (s.streak > s.longest) s.longest = s.streak;
    if (s.balance > s.high) s.high = s.balance;
    if (s.balance < s.low) s.low = s.balance;
    return s;
}

static inline void event(Wallet *s, size_t op, size_t amount) {
    *s = wallet_next(*s, op, amount);
}
