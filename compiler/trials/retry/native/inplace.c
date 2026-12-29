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

static inline void wallet_clear(Wallet *s) {
    s->held = s->ticket = s->remaining = 0;
}

static inline size_t wallet_allowance(const Wallet *s) {
    return s->day_spent < s->daily ? s->daily - s->day_spent : 0;
}

static inline void wallet_spend(Wallet *s, size_t amount) {
    s->balance -= amount;
    s->day_spent += amount;
    s->spent += amount;
}

/* Return the error code. Accounting for the event is shared by all cases. */
static inline size_t wallet_dispatch(Wallet *s, size_t op, size_t amount) {
    if (s->closed == 1) return 1;
    switch (op) {
    case 0:
        if (!amount) return 2;
        if (amount > s->ceiling - s->balance) return 3;
        s->balance += amount;
        s->credited += amount;
        break;
    case 1:
    case 8:
        if (op == 8 && s->ticket) return 11;
        if (s->frozen == 1) return 4;
        if (!amount) return 2;
        if (amount > s->balance - s->held) return 5;
        if (amount > wallet_allowance(s)) return 6;
        if (op == 1) {
            wallet_spend(s, amount);
        } else {
            s->held = amount;
            s->ticket = ++s->issued;
            s->remaining = TTL + (amount >= 100 ? 2u : 0u);
        }
        break;
    case 2:
        if (!amount) return 2;
        if (amount > s->spent - s->refunded) return 7;
        if (amount > s->ceiling - s->balance) return 3;
        s->balance += amount;
        s->refunded += amount;
        break;
    case 3:
        if (!amount) return 2;
        if (amount > s->balance - s->held) return 5;
        s->balance -= amount;
        s->fees += amount;
        break;
    case 4:
        if (amount > 10000) return 8;
        s->daily = amount;
        break;
    case 5:
        s->day_spent = 0;
        ++s->days;
        break;
    case 6:
        s->frozen = 1 - s->frozen;
        break;
    case 7:
        if (s->balance) return 9;
        s->closed = 1;
        break;
    case 9:
        if (!s->ticket || amount != s->ticket) return 12;
        if (s->frozen == 1) return 4;
        if (s->held > wallet_allowance(s)) return 6;
        amount = s->held;
        wallet_clear(s);
        if (!amount) return 2;
        if (amount > s->balance) return 5;
        wallet_spend(s, amount);
        break;
    case 10:
        if (!s->ticket || amount != s->ticket) return 12;
        wallet_clear(s);
        break;
    case 11:
        if (!s->ticket) return 12;
        if (!amount) return 2;
        if (amount > s->held) return 13;
        s->held -= amount;
        if (!s->held) wallet_clear(s);
        break;
    default:
        return 10;
    }
    return 0;
}

static inline void event(Wallet *s, size_t op, size_t amount) {
    /* The event that reduces remaining to zero can still use the ticket. */
    if (s->ticket) {
        if (s->remaining) {
            --s->remaining;
        } else {
            wallet_clear(s);
            ++s->expirations;
        }
    }
    s->last = wallet_dispatch(s, op, amount);
    if (s->last) {
        ++s->errors;
        s->streak = 0;
        return;
    }
    ++s->accepted;
    ++s->streak;
    if (s->streak > s->longest) s->longest = s->streak;
    if (s->balance > s->high) s->high = s->balance;
    if (s->balance < s->low) s->low = s->balance;
}
