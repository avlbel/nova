/* Independent Linux x86-64 ABI consumer. Link as a separate object. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define WORD(name) extern size_t fn_##name(size_t, size_t)
#define INT(name) extern int32_t fn_##name(int32_t, int32_t)
WORD(add); WORD(sub); WORD(mul); WORD(div); WORD(rem);
WORD(earlier); WORD(reverse); WORD(visit);
INT(plus); INT(minus); INT(times); INT(quotient); INT(residue); INT(bound);
extern int32_t fn_neg(int32_t);
extern bool fn_inside(int32_t, int32_t, bool);
extern bool fn_relation(size_t, size_t);
extern void fn_consume(size_t, size_t);

int main(void) {
    int op, flag;
    char left[32], right[32];
    while (scanf("%d %31s %31s %d", &op, left, right, &flag) == 4) {
        size_t a = strtoull(left, NULL, 10), b = strtoull(right, NULL, 10);
        int32_t x = 0, y = 0;
        if ((op >= 5 && op <= 11) || op == 17) {
            x = (int32_t)strtoll(left, NULL, 10);
            y = (int32_t)strtoll(right, NULL, 10);
        }
        switch (op) {
            case 0: printf("%zu\n", fn_add(a,b)); break;
            case 1: printf("%zu\n", fn_sub(a,b)); break;
            case 2: printf("%zu\n", fn_mul(a,b)); break;
            case 3: printf("%zu\n", fn_div(a,b)); break;
            case 4: printf("%zu\n", fn_rem(a,b)); break;
            case 5: printf("%d\n", fn_plus(x,y)); break;
            case 6: printf("%d\n", fn_minus(x,y)); break;
            case 7: printf("%d\n", fn_times(x,y)); break;
            case 8: printf("%d\n", fn_quotient(x,y)); break;
            case 9: printf("%d\n", fn_residue(x,y)); break;
            case 10: printf("%d\n", fn_neg(x)); break;
            case 11: printf("%d\n", fn_inside(x,y,flag != 0)); break;
            case 12: printf("%zu\n", fn_earlier(a,b)); break;
            case 13: printf("%zu\n", fn_reverse(a,b)); break;
            case 14: printf("%d\n", fn_relation(a,b)); break;
            case 15: fn_consume(a,b); puts("1"); break;
            case 16: printf("%zu\n", fn_visit(a,b)); break;
            case 17: printf("%d\n", fn_bound(x,y)); break;
            default: return 1;
        }
    }
    return !feof(stdin);
}
