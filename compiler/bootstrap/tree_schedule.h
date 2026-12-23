/* Private B4 only. targets remains live in Pending[0..n*sizeof(size_t)).
   Active is already closed. 4*h <= n, even with empty records.
   The rest needs 40*h + 8*n + 32*h bytes, at most 26*n more. */
_Static_assert(sizeof(S_CallRange) == 40 && sizeof(S_Visit) == 16, "schedule ABI");
_Static_assert(_Alignof(S_CallRange) <= _Alignof(size_t) &&
               _Alignof(S_Visit) <= _Alignof(size_t), "schedule alignment");
_Static_assert(sizeof(S_Pending) >= 34, "B4 order scratch");

static PyObject *schedule_tree(NString text, Array_0_Token *tokens,
                        Array_0_Header *heads, Array_0_usize *targets,
                        Array_0_usize *local, uint8_t *rest) {
    const size_t h=heads->len, n=tokens->len;
    if (h>n/4) {
        PyErr_SetString(PyExc_SystemError,"bad Nova header count");
        return NULL;
    }
    uint8_t *mid=rest+h*sizeof(S_CallRange);
    uint8_t *end=mid+n*sizeof(size_t);
    NStack entries={rest,0,0,h}, edges={mid,0,0,n}, plan={end,0,0,2*h};
    Array_0_CallRange ranges={enter_frame(&entries),0,(S_CallRange *)rest};
    Array_0_usize calls={enter_frame(&edges),0,(size_t *)mid};
    Array_0_Visit visits={enter_frame(&plan),0,(S_Visit *)end};
    S_CallBudget cap={h,n,2*h};
    S_Step s=fn_call_ranges(text,tokens,heads,targets,local,&ranges,&calls,cap);
    if (!s.f_status) s=fn_visit_plan(heads,&ranges,&calls,&visits,2*h);
    PyObject *result=NULL;
    if (s.f_status || visits.len>2*h || ranges.len!=h) {
        PyErr_SetString(PyExc_SystemError,"bad Nova visit bounds");
    } else {
        result=PyBytes_FromStringAndSize((const char *)visits.data,
                          (Py_ssize_t)(visits.len*sizeof(S_Visit)));
    }
    leave_frame(&visits.frame);
    leave_frame(&calls.frame);
    leave_frame(&ranges.frame);
    return result;
}
