"""One manual C body at the same ABI boundary and with the same bridge as Nova."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ir01
sys.path.insert(0, str(Path(ir01.__file__).resolve().parent / "trials" / "bundle"))
import foreign
import native


HEADER = """#include <stddef.h>
#include <stdlib.h>
typedef struct { void *data; size_t top, depth, capacity; } NStack;
typedef struct { NStack *stack; size_t mark, level; } NFrame;
typedef struct { NFrame frame; size_t len; size_t *data; } Array_0_usize;

size_t fn_refINDEX(Array_0_usize *input, Array_0_usize *output, size_t limit) {
    size_t *xs = input->data, *dst = output->data;
    size_t n = input->len, m = output->len;
    const size_t len = n < m ? n : m;
"""


def c_reference(task, index):
    predicate = foreign.PREDICATES[task][index]
    body = foreign.C_BODY[task].replace("PRED", predicate)
    bridge = native.BRIDGE.replace("CALL", "refINDEX")
    return (HEADER + body + "\n    return len;\n}\n" + bridge).replace("INDEX", str(index))
