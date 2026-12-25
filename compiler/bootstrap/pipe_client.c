/* Linux, private temporary installation. The parent of the measured processes
   retains only the cases, expected responses and a small comparison buffer. */
#define _GNU_SOURCE
#include <assert.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#ifdef NDEBUG
#error Enable assertions for this measurement
#endif

typedef struct { char *data; size_t len; } Bytes;
typedef struct { Bytes text, flags, out, err; int status; } Request;
typedef struct { pid_t pid; int input, output, error; } Process;

static const char file[] = "sample.nova";
static char buffer[16384];
static long peak;

static long long now(void) {
    struct timespec t;
    assert(!clock_gettime(CLOCK_MONOTONIC, &t));
    return 1000000000LL * t.tv_sec + t.tv_nsec;
}

static unsigned number(void) {
    uint32_t n;
    assert(fread(&n, sizeof n, 1, stdin) == 1);
    return n;
}

static Bytes blob(void) {
    unsigned n = number();
    assert(n <= 8 * 1024 * 1024);
    char *p = malloc(n + 1);
    assert(p && fread(p, 1, n, stdin) == n);
    p[n] = 0;
    return (Bytes){p, n};
}

static void send_all(int fd, Bytes b) {
    while (b.len) {
        ssize_t sent = write(fd, b.data, b.len);
        assert(sent > 0);
        b.data += sent;
        b.len -= sent;
    }
}

static Process launch(char *python, const Request *single) {
    char *args[20] = {python, "-S", "pipe_child.py", NULL};
    if (single) {
        args[2] = "nova01.py";
        args[3] = "--library";
        size_t used = 4;
        for (char *s = strtok(single->flags.data, " \n"); s; s = strtok(NULL, " \n")) {
            assert(used < 17);
            args[used++] = s;
        }
        args[used++] = "--diagnostics=json";
        args[used] = "sample.nova";
    }
    int in[2], out[2], err[2];
    assert(!pipe2(in, O_CLOEXEC) && !pipe2(out, O_CLOEXEC));
    if (single) assert(!pipe2(err, O_CLOEXEC));
    pid_t pid = fork();
    assert(pid >= 0);
    if (!pid) {
        assert(dup2(in[0], 0) == 0 && dup2(out[1], 1) == 1);
        if (single) assert(dup2(err[1], 2) == 2);
        execv(python, args);
        _exit(127);
    }
    assert(!close(in[0]) && !close(out[1]));
    if (single) assert(!close(err[1]));
    return (Process){pid, in[1], out[0], single ? err[0] : -1};
}

static void finish(pid_t pid, int expected) {
    struct rusage usage;
    int status;
    assert(wait4(pid, &status, 0, &usage) == pid);
    assert(WIFEXITED(status) && WEXITSTATUS(status) == expected);
    assert(usage.ru_maxrss > 0);
    if (usage.ru_maxrss > peak) peak = usage.ru_maxrss;
}

static int receive(int fd, Bytes *expected, size_t limit) {
    ssize_t n = read(fd, buffer, limit < sizeof buffer ? limit : sizeof buffer);
    assert(n >= 0 && (size_t)n <= expected->len);
    assert(!memcmp(expected->data, buffer, n));
    expected->len -= n;
    expected->data += n;
    return n > 0;
}

static void separate(Process p, const Request *r) {
    assert(!close(p.input));
    struct pollfd fds[2] = {{p.output, POLLIN, 0}, {p.error, POLLIN, 0}};
    Bytes refs[2] = {r->out, r->err};
    while (fds[0].fd >= 0 || fds[1].fd >= 0) {
        assert(poll(fds, 2, -1) > 0);
        for (size_t i = 0; i < 2; i++) {
            if (fds[i].revents && !receive(fds[i].fd, &refs[i], sizeof buffer)) {
                assert(!refs[i].len && !close(fds[i].fd));
                fds[i].fd = -1;
            }
        }
    }
    finish(p.pid, r->status);
}

static void exchange(Process p, const Request *r) {
    send_all(p.input, r->flags);
    char header[80];
    int n = snprintf(header, sizeof header, "%d %zu %zu\n", r->status, r->out.len, r->err.len);
    assert(n > 0 && (size_t)n < sizeof header);
    Bytes refs[3] = {{header, (size_t)n}, r->out, r->err};
    for (size_t i = 0; i < 3; i++)
        while (refs[i].len) assert(receive(p.output, &refs[i], refs[i].len));
}

/* The inherited Python launcher can affect RUSAGE_SELF. Read this executable's
   own high water mark after exec, bounding the pages inherited by its children. */
static long client_peak(void) {
    FILE *f = fopen("/proc/self/status", "r");
    long size = 0;
    assert(f);
    while (fgets(buffer, sizeof buffer, f))
        if (sscanf(buffer, "VmHWM: %ld", &size) == 1) break;
    assert(!fclose(f) && size > 0);
    return size;
}

int main(int argc, char **argv) {
    assert(argc == 3 && (!strcmp(argv[2], "fresh") || !strcmp(argv[2], "pipe")));
    int shared = !strcmp(argv[2], "pipe");
    unsigned count = number();
    assert(count && count <= 32);
    Request requests[32];
    for (unsigned i = 0; i < count; i++) {
        Request *r = &requests[i];
        r->text = blob();
        r->flags = blob();
        r->status = number();
        r->out = blob();
        r->err = blob();
        assert(r->flags.len && r->flags.len < 256 && r->flags.data[r->flags.len-1] == '\n');
        assert(r->status == 0 || r->status == 1);
    }
    assert(getchar() == EOF);
    alarm(60);
    Process p = {0};
    long long first = 0, start = now();
    for (unsigned i = 0; i < count; i++) {
        Request *r = &requests[i];
        int fd = open(file, O_WRONLY | O_CLOEXEC | O_NOFOLLOW |
                      (i == 0 ? O_CREAT | O_EXCL : O_TRUNC), 0600);
        assert(fd >= 0);
        send_all(fd, r->text);
        assert(!close(fd));
        if (shared) {
            if (!i) p = launch(argv[1], NULL);
            exchange(p, r);
        } else {
            separate(launch(argv[1], r), r);
        }
        if (!i) first = now() - start;
    }
    if (shared) {
        assert(!close(p.input));
        assert(read(p.output, buffer, 1) == 0 && !close(p.output));
        finish(p.pid, 0);
    }
    long long total = now() - start;
    alarm(0);
    assert(!unlink(file));
    long parent = client_peak();
    assert(peak > parent);
    printf("%lld %lld %ld %ld\n", total, first, peak, parent);
    for (unsigned i = 0; i < count; i++) {
        free(requests[i].text.data);
        free(requests[i].flags.data);
        free(requests[i].out.data);
        free(requests[i].err.data);
    }
}
