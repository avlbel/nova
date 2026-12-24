/* Linux LP64. The parent can observe completed stores even after abort. */
#include <assert.h>
#include <sys/mman.h>
_Static_assert(sizeof(S_Cell) == 8 && sizeof(size_t) == 8, "one usize per cell");
int main(int argc, char **argv) {
    assert(argc == 3);
    size_t nx = (size_t)(argv[1][0] - '0'), ny = (size_t)(argv[2][0] - '0');
    assert(nx <= 2 && ny <= 2);
    size_t bytes = 7 * sizeof(S_Cell);
    S_Cell *p = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_SHARED, 0, 0);
    assert(p != MAP_FAILED);
    Array_0_Cell x = {.len=nx, .data=nx ? p+1 : NULL};
    Array_0_Cell y = {.len=ny, .data=ny ? p+4 : NULL};
#ifdef LOSE_WRITE
    S_Cell tmp[2];
    memcpy(tmp, p+4, sizeof tmp);
    y.data = tmp;
#endif
#ifdef EARLY_LHS
    (void)index_of(0, nx, "11:1");
#endif
    size_t result = fn_test(&x, &y);
    assert(x.len == nx && y.len == ny);
    assert(x.data == (nx ? p+1 : NULL) && y.data == (ny ? p+4 : NULL));
    printf("%zu\n", result);
    assert(munmap(p, bytes) == 0);
    return 0;
}
