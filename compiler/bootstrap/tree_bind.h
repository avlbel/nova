/* Private B4 only. Borrow the closed B3 Pending region, never its frame. */
_Static_assert(sizeof(S_Active) == 2*sizeof(size_t), "B4 Active layout");
_Static_assert(_Alignof(S_Active) <= _Alignof(size_t), "B4 Active alignment");
_Static_assert(sizeof(size_t) + sizeof(S_Active) <= sizeof(S_Pending), "B4 scratch");

#ifdef NOVA_ORDER
#include "tree_schedule.h"
#define BOUND_REPLY 9
#else
#define BOUND_REPLY 8
#endif

static PyObject *bind_tree(NString text, Array_0_Token *tokens,
                        Array_0_usize *codes, Array_0_Header *heads,
                        Array_0_Field *fields, Array_0_usize *slots,
                        Array_0_usize *local, Array_0_Stmt *stmts,
                        Array_0_Expr *nodes, void *memory, S_Step *out, PyObject **events) {
    size_t n=tokens->len;
    uint8_t *rest=(uint8_t *)memory+n*sizeof(size_t);
    NStack answers={memory,0,0,n}, scratch={rest,0,0,n};
    Array_0_usize targets={enter_frame(&answers),0,memory};
    Array_0_Active active={enter_frame(&scratch),0,(S_Active *)rest};
    S_Step step=fn_bind_names(text,tokens,codes,heads,fields,slots,local,stmts,
                              nodes,&targets,&active,n,n);
    if (!step.f_status && targets.len!=n) step.f_status=9;
    *out=step;
    PyObject *bytes=PyBytes_FromStringAndSize((const char *)targets.data,
                    step.f_status?0:(Py_ssize_t)(n*sizeof(size_t)));
    leave_frame(&active.frame);
#ifdef NOVA_ORDER
    if (bytes && !step.f_status) {
        *events=schedule_tree(text,tokens,heads,&targets,local,rest);
        if (!*events) Py_CLEAR(bytes);
    }
#else
    (void)events;
#endif
    leave_frame(&targets.frame);
    return bytes;
}
