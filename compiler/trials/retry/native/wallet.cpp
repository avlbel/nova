#include <algorithm>
#include <cstddef>

using std::size_t;

struct Wallet {
    size_t balance = 0;
    size_t ceiling = 10000;
    size_t spent = 0;
    size_t credited = 0;
    size_t refunded = 0;
    size_t fees = 0;
    size_t day_spent = 0;
    size_t daily = DAILY;
    size_t days = 0;
    size_t high = 0;
    size_t low = 0;
    size_t accepted = 0;
    size_t errors = 0;
    size_t streak = 0;
    size_t longest = 0;
    size_t last = 0;
    size_t frozen = 0;
    size_t closed = 0;
    size_t held = 0;
    size_t ticket = 0;
    size_t issued = 0;
    size_t remaining = 0;
    size_t expirations = 0;

    size_t allowance() const {
        return daily > day_spent ? daily - day_spent : 0;
    }

    void clear_hold() {
        held = ticket = remaining = 0;
    }

    void spend(size_t amount) {
        balance -= amount;
        spent += amount;
        day_spent += amount;
    }

    size_t dispatch(size_t op, size_t amount) {
        if (closed) return 1;
        switch (op) {
        case 0:
            if (!amount) return 2;
            if (amount > ceiling - balance) return 3;
            credited += amount;
            balance += amount;
            break;
        case 1:
        case 8:
            if (op == 8 && ticket) return 11;
            if (frozen) return 4;
            if (!amount) return 2;
            if (amount > balance - held) return 5;
            if (amount > allowance()) return 6;
            if (op == 8) {
                held = amount;
                ticket = ++issued;
                remaining = TTL + (amount >= 100 ? 2 : 0);
            } else {
                spend(amount);
            }
            break;
        case 2:
            if (!amount) return 2;
            if (amount > spent - refunded) return 7;
            if (amount > ceiling - balance) return 3;
            refunded += amount;
            balance += amount;
            break;
        case 3:
            if (!amount) return 2;
            if (amount > balance - held) return 5;
            fees += amount;
            balance -= amount;
            break;
        case 4:
            if (amount > ceiling) return 8;
            daily = amount;
            break;
        case 5:
            day_spent = 0;
            ++days;
            break;
        case 6:
            frozen ^= 1;
            break;
        case 7:
            if (balance) return 9;
            closed = 1;
            break;
        case 9:
        case 10:
            if (!ticket || ticket != amount) return 12;
            if (op == 9) {
                if (frozen) return 4;
                if (held > allowance()) return 6;
                spend(held);
            }
            clear_hold();
            break;
        case 11:
            if (!ticket) return 12;
            if (!amount) return 2;
            if (amount > held) return 13;
            held -= amount;
            if (!held) clear_hold();
            break;
        default:
            return 10;
        }
        return 0;
    }
};

Wallet start(size_t initial) {
    return Wallet{.balance = initial, .high = initial, .low = initial};
}

void event(Wallet *s, size_t op, size_t amount) {
    if (s->ticket) {
        if (s->remaining) {
            --s->remaining;
        } else {
            s->clear_hold();
            ++s->expirations;
        }
    }
    s->last = s->dispatch(op, amount);
    if (s->last) {
        ++s->errors;
        s->streak = 0;
    } else {
        ++s->accepted;
        ++s->streak;
        s->longest = std::max(s->longest, s->streak);
        s->high = std::max(s->high, s->balance);
        s->low = std::min(s->low, s->balance);
    }
}
