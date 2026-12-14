#include <stdint.h>
#include <stdlib.h>

typedef struct { size_t value; uint32_t generation; } Job;
typedef struct { size_t slot; uint32_t generation; } Ticket;

size_t tickets(size_t n, size_t seed) {
    if (!n) return 0;
    Job *jobs = malloc(n * sizeof *jobs);
    Ticket *saved = malloc(n * sizeof *saved);
    if (!jobs || !saved) abort();
    for (size_t i = 0; i < n; ++i) {
        jobs[i] = (Job){(i * 13 + seed) % 1009, 1};
        saved[i] = (Ticket){i, 1};
    }
    for (size_t i = 0; i < n; i += 2 + seed % 7) {
        ++jobs[i].generation;
        jobs[i].value = seed + i;
    }
    size_t sum = 0;
    for (size_t i = 0; i < n; ++i) {
        Job *job = &jobs[saved[i].slot];
        if (job->generation == saved[i].generation)
            sum += (i + 1) * job->value;
    }
    free(saved);
    free(jobs);
    return sum;
}
