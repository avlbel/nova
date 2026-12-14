#include <stdint.h>
#include <stdlib.h>
#include <stdbool.h>

// Each process runs one workload at a fixed size.
static void *buffer(size_t bytes, int id) {
#ifdef REUSE
    static void *cache[2];
    if (cache[id]) return cache[id];
#else
    (void)id;
#endif
    void *p = malloc(bytes);
    if (!p) abort();
#ifdef REUSE
    cache[id] = p;
#endif
    return p;
}

static void release(void *p) {
#ifndef REUSE
    free(p);
#else
    (void)p;
#endif
}

static size_t sum(const size_t *a, size_t n) {
    size_t s = 0;
    for (size_t i = 0; i < n; ++i) s += a[i];
    return s;
}

static size_t *fill(size_t n, size_t seed) {
    size_t *a = buffer(n * sizeof *a, 0);
    for (size_t i = 0; i < n; ++i) a[i] = (i + seed) % 251;
    return a;
}

size_t fn_scan(size_t n, size_t seed) {
    size_t *a = fill(n, seed);
    size_t s = sum(a, n);
    release(a);
    return s;
}

size_t fn_compact(size_t n, size_t seed) {
    size_t *a = fill(n, seed);
    size_t w = 0;
    for (size_t i = 0; i < n; ++i)
        if (a[i] % 2 == 0) a[w++] = a[i];
    size_t s = sum(a, w);
    release(a);
    return s;
}

size_t fn_pair(size_t n, size_t seed) {
    size_t *a = buffer(n * sizeof *a, 0);
    size_t *b = buffer(n * sizeof *b, 1);
    for (size_t i = 0; i < n; ++i) {
        a[i] = (i + seed) % 251;
        b[i] = (i + seed) % 127;
    }
    size_t s = 0;
    for (size_t i = 0; i < n; ++i) s += a[i] * b[n - i - 1];
    release(b);
    release(a);
    return s;
}

size_t fn_scratch(size_t n, size_t seed) {
    size_t *out = buffer(n * sizeof *out, 0);
    for (size_t i = 0; i < n; ++i) {
        size_t tmp[256];
        for (size_t j = 0; j < 256; ++j) tmp[j] = (i + j + seed) % 251;
        out[i] = sum(tmp, 256);
    }
    size_t s = sum(out, n);
    release(out);
    return s;
}

typedef struct { uint32_t owner, slot, generation; } Link;
typedef struct { size_t value; uint32_t generation, next; bool live; } Slot;
typedef struct { Slot *data; size_t len; uint32_t owner, head; } Pool;

static Link insert(Pool *p, size_t v) {
    size_t i;
    if (p->head) {
        i = p->head - 1;
        p->head = p->data[i].next;
    } else {
        i = p->len++;
        p->data[i].generation = 0;
    }
    p->data[i].value = v;
    p->data[i].live = true;
    return (Link){p->owner, i, ++p->data[i].generation};
}

static bool valid(Pool *p, Link l) {
    return l.owner == p->owner && l.slot < p->len && p->data[l.slot].live &&
           p->data[l.slot].generation == l.generation;
}

size_t fn_pool(size_t n, size_t seed) {
    static uint32_t serial;
    Pool p = {buffer(n * sizeof(Slot), 0), 0, ++serial, 0};
    Link *links = buffer(n * sizeof *links, 1);
    for (size_t i = 0; i < n; ++i) links[i] = insert(&p, i + seed);
    for (size_t i = 0; i < n; i += 2) {
        Link l = links[i];
        if (valid(&p, l)) {
            p.data[l.slot].live = false;
            p.data[l.slot].next = p.head;
            p.head = l.slot + 1;
        }
        links[i] = insert(&p, i + seed + 1);
    }
    size_t s = 0;
    for (size_t i = 0; i < n; ++i) {
        if (!valid(&p, links[i])) abort();
        s += p.data[links[i].slot].value;
    }
    release(links);
    release(p.data);
    return s;
}
