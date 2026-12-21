/* Link the three original objects under disjoint external names. */
typedef void Prepare(size_t, size_t *, size_t *);
typedef void Batch(size_t, size_t *, size_t *, size_t);
extern Prepare c_prepare, shared_prepare, direct_prepare;
extern Batch c_batch, shared_batch, direct_batch;

typedef struct {
    Prepare *init;
    Batch *run;
} Kernel;

static Kernel select_kernel(char id) {
    switch (id) {
        case 'c': return (Kernel){c_prepare,c_batch};
        case 's': return (Kernel){shared_prepare,shared_batch};
        case 'd': return (Kernel){direct_prepare,direct_batch};
        default: abort();
    }
}
