#define _GNU_SOURCE
#include <dlfcn.h>
#include <malloc.h>
#include <stdio.h>
#include <stdlib.h>

typedef size_t (*Run)(size_t, size_t, size_t);

static void sample(int calls) {
    char line[256];
    long rss = 0;
    FILE *f = fopen("/proc/self/smaps_rollup", "r");
    if (!f) abort();
    while (fgets(line, sizeof line, f))
        if (sscanf(line, "Rss: %ld", &rss) == 1) break;
    fclose(f);
    if (!rss) abort();
    struct mallinfo2 m = mallinfo2();
    printf("%d,%ld,%zu\n", calls, rss, m.uordblks + m.hblkhd);
}

int main(int argc, char **argv) {
    if (argc != 3) return 1;
    void *lib = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    if (!lib) abort();
    Run run = (Run)dlsym(lib, argv[2]);
    if (!run) abort();
    for (int i = 1; i <= 1010; ++i) {
        run(12000, i, 4096);
        if (i == 10 || i == 110 || i == 1010) sample(i);
    }
    return 0;
}
