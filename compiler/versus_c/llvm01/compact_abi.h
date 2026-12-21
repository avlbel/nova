#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>

#ifdef GOOSE
#include "go.h"
typedef Item_g S_Item;
#define STOCK(x) ((x).stock_g)
_Static_assert(offsetof(Item_g, stock_g)==4 && offsetof(Item_g, id_g)==0, "Item");
#else
typedef struct { int32_t f_id, f_stock; } S_Item;
#define STOCK(x) ((x).f_stock)
#endif

typedef struct { void *data; size_t top, depth, capacity; } NStack;
typedef struct { NStack *stack; size_t mark, level; } NFrame;
typedef struct { NFrame frame; size_t len; S_Item *data; } Array_0_Item;
_Static_assert(sizeof(S_Item)==8 && sizeof(Array_0_Item)==40, "LP64");

static inline size_t finish(Array_0_Item *a, size_t write) {
    if (write>a->len) abort();
    a->len=write;
    NFrame f=a->frame;
    if (!f.stack || f.level!=f.stack->depth || write>f.stack->capacity-f.mark) abort();
    f.stack->top=f.mark+write;
    return write;
}
