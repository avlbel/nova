/* Avoid inheriting the caller's high-water memory mark via Python's fork. */
#define _GNU_SOURCE
#include <assert.h>
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>

int main(void) {
    pid_t pid = fork();
    assert(pid >= 0);
    if (!pid) {
        execl("./check", "./check", (char *)0);
        _exit(127);
    }
    struct rusage usage;
    int status;
    assert(wait4(pid, &status, 0, &usage) == pid);
    assert(WIFEXITED(status) && usage.ru_maxrss > 0);
    FILE *f = fopen("rss-kib","w");
    assert(f && fprintf(f, "%ld\n", usage.ru_maxrss) > 0);
    assert(!fclose(f));
    return WEXITSTATUS(status);
}
