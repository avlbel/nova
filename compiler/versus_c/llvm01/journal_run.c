/* Keep the Python process out of the elapsed interval and wait4 RSS floor. */
#define _GNU_SOURCE
#include <inttypes.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <sys/resource.h>
#include <time.h>

extern char **environ;

static uint64_t stamp(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc != 4) return 2;
    struct rusage usage;
    pid_t pid;
    int status;
    uint64_t start = stamp();
    if (posix_spawn(&pid, argv[1], NULL, NULL, argv+1, environ)) return 3;
    if (wait4(pid, &status, 0, &usage) != pid) return 4;
    uint64_t elapsed = stamp() - start;
    if (!WIFEXITED(status) || WEXITSTATUS(status)) return 5;
    printf("%" PRIu64 " %ld\n", elapsed, usage.ru_maxrss);
}
