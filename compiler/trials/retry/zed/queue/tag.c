#include "queue.h"

struct queue_run_trial_result queue_run_trial(uint64_t n, uint64_t seed, uint64_t width) {
    (void)n; (void)seed; (void)width;
    return (struct queue_run_trial_result){.tag = queue_run_trial_result_invalidArgument};
}

size_t trial(size_t, size_t, size_t);
int main(void) {
    (void)trial(0, 0, 1);
    return 0;
}
