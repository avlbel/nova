/* Fixed, separately compiled caller for measuring edit to answer time. */
#include <stdio.h>
#include <string.h>
#include "array_abi.h"

extern size_t fn_work(Array_0_usize *);

int main(void) {
    const size_t words[] = {11,22,33,13,8,105,259,932};
    size_t buf[10] = {0};
    memcpy(buf+1, words, sizeof(words));
    NStack stack = {buf+1,8,1,8};
    Array_0_usize xs = {{&stack,0,1},8,buf+1};
    size_t value = fn_work(&xs);
    if (memcmp(words,buf+1,sizeof(words)) || buf[0] || buf[9] ||
        xs.len != 8 || xs.data != buf+1 || xs.frame.stack != &stack ||
        xs.frame.mark || xs.frame.level != 1 || stack.data != buf+1 ||
        stack.top != 8 || stack.depth != 1 || stack.capacity != 8) return 2;
    printf("%zu\n",value);
}
