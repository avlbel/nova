/* Measurement controls. Change physical usage without doing file I/O. */
#include <stdlib.h>

int main(void) {
    volatile unsigned char *p = malloc(BYTES);
    if (!p) return 1;
    for (size_t i = 0; i < BYTES; i += 4096) p[i] = 1;
    free((void *)p);
    return 0;
}
