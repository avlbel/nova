// Included after each workload's Row declaration.
static inline Ticket ticket(const Row *p, uint32_t k) {
    return (Ticket){k, p[k].id ? VERSION(p[k]) : 0};
}
static inline bool valid(const Row *p, size_t count, Ticket h) {
    return h.key < count && p[h.key].id && VERSION(p[h.key]) == h.version;
}
static inline Link link_to(const Row *p, uint32_t k) {
#ifdef MATCHED
    return ticket(p, k);
#else
    (void)p;
    return k;
#endif
}
static inline bool present(const Row *p, size_t count, Link h) {
#ifdef MATCHED
    return valid(p, count, h);
#else
    (void)p;
    (void)count;
    return h != NIL;
#endif
}
