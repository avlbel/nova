/* Linux. The compiler's stdout must be empty. Report measurements there
   only after checking wait4. Forward stderr unchanged, including on exit 2. */
#define _GNU_SOURCE
#include <errno.h>
#include <inttypes.h>
#include <spawn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return UINT64_C(1000000000) * t.tv_sec + t.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    struct rusage stats;
    int status;
    pid_t pid;
    const uint64_t start = now();
    if (posix_spawn(&pid, argv[1], NULL, NULL, argv+1, environ)) return 3;
    while (wait4(pid, &status, 0, &stats) == -1) {
        if (errno != EINTR) return 4;
    }
    const uint64_t stop = now();
    if (!WIFEXITED(status)) return 5;
    if (stop <= start || stats.ru_maxrss <= 0) return 6;
    if (printf("%" PRIu64 " %ld\n", stop-start, stats.ru_maxrss) <= 0 || fflush(stdout)) return 7;
    return WEXITSTATUS(status);
}
