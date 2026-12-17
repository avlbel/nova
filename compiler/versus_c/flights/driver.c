#define _DEFAULT_SOURCE
#include "../csv/api.h"
#include <stdio.h>
#include <time.h>

#ifdef GOOSE
typedef Flight_g Flight;
#else
typedef struct { size_t f_hour, f_miles; } Flight;
void aggregate(Flight *, size_t, size_t *);
#endif
#ifdef NOVA
void query(sl_u8, size_t *);
#endif

static Flight *flights;
static size_t used, capacity, expected[24];
static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * 1000000000ull + t.tv_nsec;
}
static size_t peak(void) {
    char line[256];
    size_t kb = 0;
    FILE *f = fopen("/proc/self/status", "r");
    if (!f) abort();
    while (fgets(line, sizeof line, f))
        if (sscanf(line, "VmHWM: %zu", &kb) == 1) break;
    fclose(f);
    return kb;
}
static size_t decimal(sl_u8 bytes, sl_u32 cuts, size_t col) {
    size_t a = cuts.data[col], b = cuts.data[col+1], n = 0;
    if (b <= a || b-a > 5 || b > (size_t)bytes.len) abort();
    for (; a<b; ++a) {
        unsigned digit = bytes.data[a] - '0';
        if (digit > 9) abort();
        n = n*10 + digit;
    }
    return n;
}
// Common projection for all native CSV parsers, including Nova.
void publish(sl_u8 bytes, sl_u32 cuts, sl_u64 rows) {
    used = 0;
    if (rows.len != (int64_t)capacity || cuts.len != 20*rows.len+1) abort();
    for (size_t i=0; i<capacity; ++i) {
        size_t pos = 20*i;
        if (rows.data[i] != pos+20) abort();
        if (cuts.data[pos+4] == cuts.data[pos+5]) continue;
        size_t hour = decimal(bytes, cuts, pos+17);
        size_t miles = decimal(bytes, cuts, pos+16);
        if (hour >= 24) abort();
        flights[used++] = (Flight){hour,miles};
    }
}

static void check_report(sl_u8 input, int stage) {
    size_t out[24] = {0};
#ifdef NOVA
    if (stage == 2) {
        query(input, out);
    } else
#endif
    {
        if (stage == 1 && !parse(input)) abort();
#ifdef GOOSE
        report((sl_Flight_g){flights,used}, (sl_u64){out,24});
#else
        aggregate(flights,used,out);
#endif
    }
    if (memcmp(out, expected, sizeof out)) abort();
}

int main(int argc, char **argv) {
    if (argc != 2 || sizeof(size_t) != 8) return 1;
    FILE *f = fopen(argv[1],"rb");
    size_t n;
    if (!f || fread(&n,8,1,f)!=1 || n>8*1024*1024 ||
        fread(&capacity,8,1,f)!=1 || capacity>40000 ||
        fread(expected,8,24,f)!=24) abort();
    sl_u8 input = {malloc(n+1),n};
    flights = malloc((capacity+1)*sizeof(*flights));
    if (!flights || !input.data || fread(input.data,1,n,f)!=n) abort();
    fclose(f);
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    if (!parse(input)) abort();
    const int reps[] = {50,3,3};
#ifdef NOVA
    const int stages = 3;
#else
    const int stages = 2;
#endif
    for (int i=0; i<stages; ++i) {
        check_report(input, i);
        uint64_t t = now();
        for (int j=0; j<reps[i]; ++j) check_report(input, i);
        t = now()-t;
        printf("%d %d %lu %zu\n",i,reps[i],t,peak());
    }
#ifdef GOOSE
    goose_exit();
#endif
    free(flights);
    free(input.data);
}
