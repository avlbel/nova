#include <stddef.h>
#include "go.h"

size_t run(size_t n, void *data) {
    return report((sl_u64){data,n});
}
