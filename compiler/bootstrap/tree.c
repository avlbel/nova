/* Private CPython adapter. Nova owns the grammar. No borrowed views escape. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include "bridge.c"
#include "python_tokens.h"
#ifdef NOVA_B4
#include "tree_bind.h"
#endif

_Static_assert(sizeof(S_Header)==48 && sizeof(S_Field)==24 &&
               sizeof(S_Stmt)==64 && sizeof(S_Expr)==40, "LP64 tree layout");

static int literal(PyObject *values, NString text, S_Token t, size_t at) {
    S_LiteralSize value=fn_literal_size(text,t);
    if (!value.f_valid || value.f_bytes>t.f_end-t.f_start) {
        PyErr_SetString(PyExc_SystemError,"bad Nova literal");
        return 0;
    }
    const size_t n=value.f_bytes;
    if (n>PY_SSIZE_T_MAX/sizeof(size_t)) {
        PyErr_NoMemory();
        return 0;
    }
    size_t *data=PyMem_Malloc((n?n:1)*sizeof(*data));
    if (!data) {
        PyErr_NoMemory();
        return 0;
    }
    NStack stack={data,0,0,n};
    Array_0_usize bytes={enter_frame(&stack),0,data};
    int ok=fn_literal_into(text,t,&bytes,n) && bytes.len==n && stack.top==n;
    leave_frame(&bytes.frame);
    PyObject *result=PyBytes_FromStringAndSize(NULL,(Py_ssize_t)n);
    PyObject *key=PyLong_FromSize_t(at);
    if (result && key && ok) {
        for (size_t j=0;j<n;++j) {
            if (data[j]>255) { ok=0; break; }
            PyBytes_AS_STRING(result)[j]=(char)(uint8_t)data[j];
        }
        if (ok) ok=PyDict_SetItem(values,key,result)==0;
    } else ok=0;
    Py_XDECREF(key);
    Py_XDECREF(result);
    PyMem_Free(data);
    if (!ok && !PyErr_Occurred()) PyErr_SetString(PyExc_SystemError,"bad Nova bytes");
    return ok;
}

// Keep the original token indices used by tree_adapter.reject. The range
// diagnostic points to the type, and the duplicate quotes the previous name.
static PyObject *error_items(const char *text, size_t n, const S_Token *buf,
                             S_Step step) {
    size_t at=step.f_at, other=at;
    // Both at and first have already been checked against the token count.
    if (step.f_status==2) {
        if (!at) {
            PyErr_SetString(PyExc_SystemError,"bad Nova duplicate position");
            return NULL;
        }
        other=at-1;
    } else if (step.f_status==10 || step.f_status==11) {
        other=step.f_first;
    }
    PyObject *items=PyDict_New();
    if (!items) return NULL;
    size_t i=at;
    for (;;) {
        PyObject *key=PyLong_FromSize_t(i);
        PyObject *value=key?pair(text,n,buf[i]):NULL;
        int ok=value && PyDict_SetItem(items,key,value)==0;
        Py_XDECREF(value);
        Py_XDECREF(key);
        if (!ok) {
            Py_DECREF(items);
            return NULL;
        }
        if (i==other) return items;
        i=other;
    }
}

// One token can start at most one node of each output array. Each suspended
// expression consumes at least one token. All segments have word alignment.
#define ARRAY(name, Tag, type)                                             \
    NStack name##_stack={cursor,0,0,count};                                \
    Array_0_##Tag name={enter_frame(&name##_stack),0,(type *)cursor};      \
    cursor+=count*sizeof(type)

#define COPY(slot, array) do {                                             \
    PyObject *part=PyBytes_FromStringAndSize((const char *)array.data,     \
        step.f_status?0:(Py_ssize_t)(array.len*sizeof(*array.data)));      \
    if (!part) goto failed;                                               \
    PyTuple_SET_ITEM(result,slot,part);                                   \
} while(0)

static PyObject *parse(PyObject *self, PyObject *source) {
    (void)self;
    if (!PyUnicode_Check(source)) {
        PyErr_SetString(PyExc_TypeError,"Nova parser needs str");
        return NULL;
    }
    Py_ssize_t length;
    const char *input=PyUnicode_AsUTF8AndSize(source,&length);
    if (!input) return NULL;
    NString text={(const uint8_t *)input,(size_t)length};
    size_t count;
    S_Token *buf=input_tokens(input,(size_t)length,&count);
    if (!buf) return NULL;
    const size_t width=3*sizeof(size_t)+sizeof(S_Header)+sizeof(S_Field)
                       +sizeof(S_Stmt)+sizeof(S_Expr)+sizeof(S_Pending);
    uint8_t *work=count<=PY_SSIZE_T_MAX/width?PyMem_Malloc(count*width):NULL;
    if (!work) {
        PyMem_Free(buf);
        return PyErr_NoMemory();
    }
    uint8_t *cursor=work;
    NStack input_stack={buf,0,0,count};
    Array_0_Token tokens={enter_frame(&input_stack),count,buf};
    input_stack.top=count;
    ARRAY(codes,usize,size_t);
    ARRAY(slots,usize,size_t);
    ARRAY(local,usize,size_t);
    ARRAY(heads,Header,S_Header);
    ARRAY(fields,Field,S_Field);
    ARRAY(stmts,Stmt,S_Stmt);
    ARRAY(nodes,Expr,S_Expr);
    ARRAY(stack,Pending,S_Pending);
    PyObject *result=NULL;
    if (cursor!=work+count*width ||
        !fn_index_names(text,&tokens,&codes,&slots,count,count)) {
        PyErr_SetString(PyExc_SystemError,"bad Nova name index");
        goto done;
    }
    S_Budget budget={count,count,count};
    S_BodyBudget cap={count,count,count};
    S_Step step=fn_parse_file(text,&tokens,&codes,&heads,&fields,&slots,&local,
                              &stmts,&nodes,&stack,budget,cap);
    if (step.f_at>=count || step.f_first>=count || step.f_status==9) {
        PyErr_SetString(PyExc_SystemError,"Nova parser exceeded token bound");
        goto done;
    }
#ifdef NOVA_B4
    PyObject *events=NULL;
    result=PyTuple_New(BOUND_REPLY);
    if (!result) goto done;
    leave_frame(&stack.frame);
    PyObject *links=step.f_status ? PyBytes_FromStringAndSize(NULL,0)
        : bind_tree(text,&tokens,&codes,&heads,&fields,&slots,&local,
                    &stmts,&nodes,stack_stack.data,&step,&events);
    if (!links) goto failed;
    PyTuple_SET_ITEM(result,7,links);
#ifdef NOVA_ORDER
    if (!events && step.f_status) events=PyBytes_FromStringAndSize(NULL,0);
    if (!events) goto failed;
    PyTuple_SET_ITEM(result,8,events);
#endif
    if (step.f_at>=count || (step.f_status==0 && step.f_at!=count-1) ||
        step.f_status==9) {
        PyErr_SetString(PyExc_SystemError,"bad Nova binding bounds");
        goto failed;
    }
#else
    result=PyTuple_New(7);
    if (!result) goto done;
#endif
    PyObject *status=Py_BuildValue("(nnni)",(Py_ssize_t)step.f_status,
        (Py_ssize_t)step.f_at,(Py_ssize_t)step.f_first,(int)step.f_split);
    if (!status) goto failed;
    PyTuple_SET_ITEM(result,0,status);
    PyObject *items=step.f_status
        ?error_items(input,(size_t)length,buf,step)
        :item_list(input,(size_t)length,buf,count);
    if (!items) goto failed;
    PyTuple_SET_ITEM(result,1,items);
    COPY(2,heads);
    COPY(3,fields);
    COPY(4,stmts);
    COPY(5,nodes);
    PyObject *values=PyDict_New();
    if (!values) goto failed;
    PyTuple_SET_ITEM(result,6,values);
    if (!step.f_status) {
        for (size_t i=0;i<nodes.len;++i) {
            S_Expr node=nodes.data[i];
            if (node.f_at>=count) {
                PyErr_SetString(PyExc_SystemError,"bad Nova node position");
                goto failed;
            }
            if (node.f_kind==3 && !literal(values,text,buf[node.f_at],node.f_at))
                goto failed;
        }
    }
    goto done;
failed:
    Py_CLEAR(result);
done:
    leave_frame(&stack.frame);
    leave_frame(&nodes.frame);
    leave_frame(&stmts.frame);
    leave_frame(&fields.frame);
    leave_frame(&heads.frame);
    leave_frame(&local.frame);
    leave_frame(&slots.frame);
    leave_frame(&codes.frame);
    leave_frame(&tokens.frame);
    PyMem_Free(work);
    PyMem_Free(buf);
    return result;
}

static PyMethodDef methods[]={
    {"parse",parse,METH_O,"Return the entire Nova B3 parse result."},
    {NULL,NULL,0,NULL}
};

static struct PyModuleDef module={
    PyModuleDef_HEAD_INIT,"_nova_parse",NULL,0,methods,NULL,NULL,NULL,NULL
};

PyMODINIT_FUNC PyInit__nova_parse(void) { return PyModule_Create(&module); }
