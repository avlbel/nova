/* Основа — compiler/queue/solutions/c1/queue.c. Ключ задаёт место в списке.
   По контракту ключи и сторож <= 4096, id <= 5000000, r < 2^31. */
#include <stdint.h>
#include <stdlib.h>

typedef uint16_t Key;
typedef struct {
    Key key;
    uint32_t id;
} Handle;

typedef struct {
    uint32_t id;
    Key prev, next;
    Handle dependency;
} Job;

static int live(const Job *q, Handle h) {
    return h.id && q[h.key].id == h.id;
}

static void detach(Job *q, Key k) {
    Key left = q[k].prev, right = q[k].next;
    q[left].next = right;
    q[right].prev = left;
}

static void insert_after(Job *q, Key left, Key k) {
    Key right = q[left].next;
    q[k].prev = left;
    q[k].next = right;
    q[left].next = k;
    q[right].prev = k;
}

static uint32_t erase(Job *q, Key k) {
    uint32_t id = q[k].id;
    if (id) {
        detach(q, k);
        q[k].id = 0;
    }
    return id;
}

static Key retry_key(Key a, Key b, Key width) {
    _Static_assert(SELECTOR >= 0 && SELECTOR <= 3, "invalid SELECTOR");
    if (SELECTOR == 0) return a;
    if (SELECTOR == 1) return b;
    unsigned sum = a + (SELECTOR == 2 ? b : 1u);
    return (Key)(sum < width ? sum : sum - width);
}

size_t run(size_t n, size_t seed, size_t width) {
    const Key end = (Key)width;
    Job *q = calloc(width + 1, sizeof *q);
    Handle *marks = calloc(width, sizeof *marks);
    if (!q || !marks) abort();
    q[end].prev = q[end].next = end;
    size_t r = seed, hash = 0;
    for (uint32_t i = 0; i < n; ++i) {
        r = (r * 48271 + 1) % 2147483647;
        Key a = (Key)((uint32_t)r / 8 % end);
        Key b = (Key)((uint32_t)r / 65536 % end);
        uint32_t result = 0;
        switch (r % 8) {
        case 0:
            if (!q[a].id) {
                q[a].id = result = i + 1;
                q[a].dependency = (Handle){0};
                insert_after(q, q[end].prev, a);
            }
            break;
        case 1:
            erase(q, a);
            q[a].dependency = (Handle){b, q[b].id};
            q[a].id = result = i + 1;
            insert_after(q, i % 2 ? q[end].prev : end, a);
            break;
        case 2:
            result = erase(q, a);
            break;
        case 3: {
            Key k = q[end].next;
            while (k != end && live(q, q[k].dependency)) k = q[k].next;
            if (k != end) result = erase(q, k);
            break;
        }
        case 4:
            result = q[a].id;
            marks[b] = (Handle){a, result};
            break;
        case 5:
            if (live(q, marks[b])) result = erase(q, marks[b].key);
            marks[b] = (Handle){0};
            break;
        case 6: {
            Key k = retry_key(a, b, end);
            if (q[k].id && !live(q, q[k].dependency)) {
                result = q[k].id;
                if (q[k].next != end) {
                    detach(q, k);
                    insert_after(q, q[end].prev, k);
                }
            }
            break;
        }
        case 7: {
            Handle h = marks[b];
            if (live(q, h) && !live(q, q[h.key].dependency)) result = h.id;
            break;
        }
        }
        hash = (hash * MULT + result) % 1000000007;
    }
    free(marks);
    free(q);
    return hash;
}
