#include <stdlib.h>

typedef struct {
    size_t key, id;
} Handle;

typedef struct {
    size_t id, prev, next;
    Handle dependency;
} Job;

static size_t lookup(const Job *q, Handle handle) {
    return q[handle.key].id == handle.id ? handle.id : 0;
}

static size_t erase(Job *q, size_t key) {
    Job job = q[key];
    if (job.id) {
        q[job.prev].next = job.next;
        q[job.next].prev = job.prev;
        q[key] = (Job){0};
    }
    return job.id;
}

size_t run(size_t n, size_t seed, size_t width) {
    /* Slots are indexed by key, with width as the list sentinel. */
    Job *q = calloc(width + 1, sizeof *q);
    Handle *saved = calloc(width, sizeof *saved);
    if (!q || !saved) abort();
    q[width].prev = q[width].next = width;
    size_t hash = 0, r = seed;
    for (size_t i = 0; i < n; ++i) {
        r = (r * 48271 + 1) % 2147483647;
        size_t op = r % 8;
        size_t a = r / 8 % width;
        size_t b = r / 65536 % width;
        size_t result = 0;
        if (op == 1 || (op == 0 && !q[a].id)) {
            erase(q, a);
            Handle dependency = {b, op == 1 ? q[b].id : 0};
            size_t prev = op == 1 && i % 2 == 0 ? width : q[width].prev;
            size_t next = q[prev].next;
            result = i + 1;
            q[a] = (Job){result, prev, next, dependency};
            q[prev].next = q[next].prev = a;
        }
        if (op == 2)
            result = erase(q, a);
        if (op == 3) {
            size_t key = q[width].next;
            while (key != width && lookup(q, q[key].dependency))
                key = q[key].next;
            if (key != width) result = erase(q, key);
        }
        if (op == 4) {
            result = q[a].id;
            saved[b] = (Handle){a, result};
        }
        if (op == 5 || op == 7) {
            result = lookup(q, saved[b]);
            if (op == 5) {
                if (result) erase(q, saved[b].key);
                saved[b] = (Handle){0};
            }
        }
        if (op == 6)
            result = q[a].id;
        hash = (hash * 65537 + result) % 1000000007;
    }
    free(saved);
    free(q);
    return hash;
}
