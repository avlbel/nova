#include "generated.h"
#include "api.h"

uint64_t parse(sl_u8 input) {
    Array_0_String fields = open_Array_0_String(NULL, "fixture");
    Array_0_usize ends = open_Array_0_usize(NULL, "fixture");
    bool ok = fn_parse_csv((NString){input.data, input.len}, &fields, &ends);
    if (ok) {
        publish((sl_u8){fields.data, fields.cuts[fields.len]},
                (sl_u32){fields.cuts, fields.len+1},
                (sl_u64){ends.data, ends.len});
    } else if (fields.len || ends.len) abort();
    leave_frame(&ends.frame);
    text_close(&fields);
    return ok;
}
