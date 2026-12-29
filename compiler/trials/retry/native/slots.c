/* Ручной C по алгоритму compiler/queue/solutions/nova2/queue.nova.
   Слот 0 — сторож списка. На каждый из width ключей не более одного
   задания, поэтому достаточно width + 1 слотов. По контракту width <=
   4096, id <= 5000000, r < 2^31. */
#include <stdint.h>
#include <stdlib.h>

typedef uint16_t Index;
typedef struct {
    uint32_t id, dependency_id;
    Index key, dependency, prev, next;
} Slot;

typedef struct {
    Index slot;
    uint32_t id;
} Bookmark;

static int ready(const Slot *q, Index s) {
    Index dep = q[s].dependency;
    return !dep || q[dep].id != q[s].dependency_id;
}

static void detach(Slot *q, Index s) {
    Index left = q[s].prev, right = q[s].next;
    q[left].next = right;
    q[right].prev = left;
}

static void insert_before(Slot *q, Index right, Index s) {
    Index left = q[right].prev;
    q[s].prev = left;
    q[s].next = right;
    q[left].next = s;
    q[right].prev = s;
}

static Index retry_key(Index a, Index b, Index width) {
    _Static_assert(SELECTOR >= 0 && SELECTOR <= 3, "invalid SELECTOR");
    if (SELECTOR == 0) return a;
    if (SELECTOR == 1) return b;
    unsigned sum = a + (SELECTOR == 2 ? b : 1u);
    return (Index)(sum < width ? sum : sum - width);
}

size_t run(size_t n, size_t seed, size_t width) {
    const Index count = (Index)width;
    Slot *q = calloc(width + 1, sizeof *q);
    Index *slots = calloc(width, sizeof *slots);
    Bookmark *marks = calloc(width, sizeof *marks);
    if (!q || !slots || !marks) abort();
    Index unused = 0, last = 0;
    size_t r = seed, hash = 0;
    for (uint32_t i = 0; i < n; ++i) {
        r = (r * 48271 + 1) % 2147483647;
        unsigned op = r % 8;
        Index a = (Index)((uint32_t)r / 8 % count);
        Index b = (Index)((uint32_t)r / 65536 % count);
        uint32_t result = 0;
        Index victim = 0;
        switch (op) {
        case 1:
        case 2:
            victim = slots[a];
            break;
        case 3:
            victim = q[0].next;
            while (victim && !ready(q, victim)) victim = q[victim].next;
            break;
        case 4:
            result = q[slots[a]].id;
            marks[b] = (Bookmark){slots[a], result};
            break;
        case 5: {
            Bookmark h = marks[b];
            marks[b] = (Bookmark){0};
            if (q[h.slot].id == h.id) victim = h.slot;
            break;
        }
        case 6: {
            Index s = slots[retry_key(a, b, count)];
            if (s && ready(q, s)) {
                result = q[s].id;
                if (q[s].next) {
                    detach(q, s);
                    insert_before(q, 0, s);
                }
            }
            break;
        }
        case 7: {
            Bookmark h = marks[b];
            if (h.slot && q[h.slot].id == h.id && ready(q, h.slot))
                result = h.id;
            break;
        }
        }
        if (victim) {
            result = q[victim].id;
            slots[q[victim].key] = 0;
            detach(q, victim);
            q[victim].id = 0;
            q[victim].next = unused;
            unused = victim;
        }
        if (op == 1 || (op == 0 && !slots[a])) {
            Index dep = op == 1 ? slots[b] : 0;
            Index right = op == 1 && i % 2 == 0 ? q[0].next : 0;
            Index s = unused;
            if (s) unused = q[s].next;
            else s = ++last;
            result = i + 1;
            q[s].id = result;
            q[s].key = a;
            q[s].dependency = dep;
            q[s].dependency_id = q[dep].id;
            insert_before(q, right, s);
            slots[a] = s;
        }
        hash = (hash * MULT + result) % 1000000007;
    }
    free(marks);
    free(slots);
    free(q);
    return hash;
}
