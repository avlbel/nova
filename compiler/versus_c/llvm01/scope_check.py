"""Check both outcomes of every accepted borrow pattern, frames and traps."""

import reach_check as rc
from test_borrow_scope01 import BLOCK, LOCAL, NAME, ROW
from test_borrow_exit01 import EARLY, LEAVE, NEXT

FAULT = """fn fault(flag: bool) -> i32 {
    var a = Array<Row>()
    a.push(Row { id: 1 })
    let r = &a[0]
    if flag {
        a.remove(0)
        return a[0].id
    }
    a.push(Row { id: 2 })
    a.push(Row { id: 3 })
    return r.id
}
"""
SOURCE = (
    ROW
    + NAME
    + BLOCK
    + LOCAL
    + EARLY
    + LEAVE.replace("route(", "leave(")
    + NEXT.replace("route(", "next(")
    + FAULT
)
HARNESS = """
#include <assert.h>
#define FREE(lanes) do { \\
    for(size_t j=0;j<sizeof(lanes)/sizeof(NStack);j++) \\
        assert(!lanes[j].depth && !lanes[j].top); \\
} while(0)
int main(int argc, char **argv){
    if(argc==2) return fn_fault(argv[1][0]=='1');
    for(int i=0;i<100;i++) for(int flag=0;flag<2;flag++){
        assert(fn_by_name()==12);
        if(flag || NOVA_CAP>1) assert(fn_by_block(flag)==(flag?7:9));
        assert(fn_by_loop(i)==9*i);
        assert(fn_route(flag,false)==(flag?12:9));
        assert(fn_leave(flag,false)==(flag?17:9));
        assert(fn_next(flag,false)==(flag?0:6));
        FREE(lanes_Array_0_i32);
        FREE(lanes_Array_0_Row);
    }
    return 0;
}
"""


def errors(cap):
    return (
        (["1"], rc.fail_at("a[0].id", "index out of range", SOURCE)),
        (
            ["0"],
            rc.fail_at(f"a.push(Row {{ id: {cap + 1} }})", "stack capacity", SOURCE),
        ),
    )


if __name__ == "__main__":
    rc.main(SOURCE, HARNESS, errors)
