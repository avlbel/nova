/* CPython adapter for a private compiler build. One immutable UTF-8 input.
   The GIL stays held. No borrowed views escape the call. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include "bridge.c"

static PyObject *pair(const char *text, size_t n, S_Token t) {
    if (t.f_start > t.f_end || t.f_end > n || t.f_kind > 2 ||
        (t.f_kind == 2 ? t.f_start != n || t.f_line || t.f_column
                       : !t.f_line || !t.f_column)) {
        PyErr_SetString(PyExc_SystemError, "invalid Nova token");
        return NULL;
    }
    if (t.f_kind == 2) return Py_BuildValue("(ss)", "", "EOF");
    PyObject *token = t.f_kind ? PyUnicode_FromString("\n") :
        PyUnicode_DecodeUTF8(text + t.f_start, (Py_ssize_t)(t.f_end-t.f_start), NULL);
    if (!token) return NULL;
    PyObject *site = PyUnicode_FromFormat("%zu:%zu", t.f_line, t.f_column);
    PyObject *result = site ? PyTuple_Pack(2, token, site) : NULL;
    Py_XDECREF(site);
    Py_DECREF(token);
    return result;
}

static PyObject *items(PyObject *self, PyObject *source) {
    (void)self;
    if (!PyUnicode_Check(source)) {
        PyErr_SetString(PyExc_TypeError, "Nova lexer needs str");
        return NULL;
    }
    Py_ssize_t length;
    const char *text = PyUnicode_AsUTF8AndSize(source, &length);
    if (!text) return NULL;
    size_t n = (size_t)length, max = n + 2;
    size_t cap = n/3 + 32;
    if (cap > max) cap = max;
    S_Token *out;
    size_t used;
    for (;;) {
        if (cap > PY_SSIZE_T_MAX / sizeof(*out)) return PyErr_NoMemory();
        out = PyMem_Malloc(cap * sizeof(*out));
        if (!out) return PyErr_NoMemory();
        used = scan((const uint8_t *)text, n, out, cap);
        if (used != SIZE_MAX) break;
        PyMem_Free(out);
        if (cap == max) {
            PyErr_SetString(PyExc_SystemError, "Nova token bound exceeded");
            return NULL;
        }
        cap = cap > max/2 ? max : cap*2;
    }
    PyObject *list = PyList_New((Py_ssize_t)used);
    if (list) {
        for (size_t i = 0; i < used; ++i) {
            PyObject *item = pair(text, n, out[i]);
            if (!item) {
                Py_CLEAR(list);
                break;
            }
            PyList_SET_ITEM(list, (Py_ssize_t)i, item);
        }
    }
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
