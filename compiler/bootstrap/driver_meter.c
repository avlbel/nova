/* Linux. The small parent avoids inheriting a Python-sized high water mark.
   stdin/out/err point to already-open files provided by driver_time.py. */
#define _GNU_SOURCE
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#ifdef NDEBUG
#error Enable assertions for this measurement
#endif

static long long now(void) {
    struct timespec t;
    assert(clock_gettime(CLOCK_MONOTONIC, &t) == 0);
    return 1000000000LL * t.tv_sec + t.tv_nsec;
}

int main(int argc, char **argv) {
    assert(argc >= 3);
    int status;
    struct rusage usage;
    long long start = now();
    pid_t pid = fork();
    assert(pid >= 0);
    if (!pid) {
        execv(argv[2], &argv[2]);
        _exit(127);
    }
    assert(wait4(pid, &status, 0, &usage) == pid);
    long long elapsed = now() - start;
    assert(WIFEXITED(status));
    FILE *f = fopen(argv[1], "w");
    assert(f && fprintf(f, "%lld %ld\n", elapsed, usage.ru_maxrss) > 0);
    assert(!fclose(f));
    return WEXITSTATUS(status);
}
