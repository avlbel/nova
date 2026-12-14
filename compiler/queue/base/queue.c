#include <stdlib.h>

typedef struct {
    size_t key, id;
} Job;

static size_t find(const Job *q, size_t len, size_t key) {
    for (size_t j = 0; j < len; ++j)
        if (q[j].key == key) return j;
    return len;
}

static size_t erase(Job *q, size_t *len, size_t at) {
    size_t id = q[at].id;
    --*len;
    for (size_t j = at; j < *len; ++j) q[j] = q[j + 1];
    return id;
}

size_t run(size_t n, size_t seed, size_t width) {
    Job *q = malloc(width * sizeof *q);
    if (!q) abort();
    size_t len = 0, hash = 0, r = seed;
    for (size_t i = 0; i < n; ++i) {
        r = (r * 48271 + 1) % 2147483647;
        size_t op = r % 8;
        size_t a = r / 8 % width;
        size_t b = r / 65536 % width;
        size_t result = 0;
        size_t at = find(q, len, a);
        if (op == 0 && at == len) {
            result = i + 1;
            q[len++] = (Job){a, result};
        }
        if (op == 2 && at < len)
            result = erase(q, &len, at);
        if (op == 3 && len)
            result = erase(q, &len, 0);
        if (op == 6 && at < len)
            result = q[at].id;
        hash = (hash * 65537 + result) % 1000000007;
    }
    free(q);
    return hash;
}
