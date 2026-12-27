/* Separate entry point. The single-module decision and its scratch lifetime
   remain those of native_check_driver.c. Never include a path in the JSON. */
#define B4_SERIES
static char series_error[192];
#include "native_check_driver.c"

static int check_path(const char *path) {
    static uint8_t input[INPUT + 1];
    FILE *f = fopen(path, "rb");
    if (!f) return 1;
    size_t n = fread(input, 1, sizeof input, f);
    int failed = ferror(f);
    if (fclose(f) || failed) return 1;
    if (n > INPUT) return refusal("B4_INPUT", "size", NULL);
    return check_input((NString){input, n});
}

int main(int argc, char **argv) {
    if (argc < 2 || argc > 17) {
        if (refusal("B4_INPUT", "arguments", NULL) != 2) return 1;
        if (fprintf(stderr, "%s\n", series_error) < 0 || fflush(stderr)) return 1;
        return 2;
    }
    int failed = 0;
    for (int i = 1; i < argc; ++i) {
        series_error[0] = 0;
        int status = check_path(argv[i]);
        if (status == 1) failed = 1;
        if (status == 2 && !series_error[0]) return 1;
#ifdef B4_BRIEF
        /* A refusal is already an unambiguous single-line JSON object. */
        const char *line = status == 2 ? series_error : (status == 1 ? "1" : "0");
        if (printf("%s\n", line) < 0 || fflush(stdout)) return 1;
#else
        if (printf("{\"status\":%d,\"error\":%s}\n", status,
                   status == 2 ? series_error : "null") < 0 || fflush(stdout)) return 1;
#endif
    }
    return failed;
}
