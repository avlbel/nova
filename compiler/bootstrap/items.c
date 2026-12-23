/* CPython adapter for a private compiler build. One immutable UTF-8 input.
   The GIL stays held. No borrowed views escape the call. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include "bridge.c"

#include "python_tokens.h"

static PyObject *items(PyObject *self, PyObject *source) {
    (void)self;
    if (!PyUnicode_Check(source)) {
        PyErr_SetString(PyExc_TypeError, "Nova lexer needs str");
        return NULL;
    }
    Py_ssize_t length;
    const char *text = PyUnicode_AsUTF8AndSize(source, &length);
    if (!text) return NULL;
    size_t used;
    S_Token *out=input_tokens(text,(size_t)length,&used);
    if (!out) return NULL;
    PyObject *list=item_list(text,(size_t)length,out,used);
    PyMem_Free(out);
    return list;
}

static PyMethodDef methods[] = {
    {"items", items, METH_O, "Return the exact Parser.items list for one str."},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "_nova_lex", NULL, 0, methods, NULL, NULL, NULL, NULL
};

PyMODINIT_FUNC PyInit__nova_lex(void) { return PyModule_Create(&module); }
