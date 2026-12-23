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

static S_Token *input_tokens(const char *text, size_t n, size_t *count) {
    size_t max = n+2;
    size_t cap = n/3 + 32;
    if (cap > max) cap = max;
    S_Token *out;
    size_t used;
    for (;;) {
        if (cap > PY_SSIZE_T_MAX / sizeof(*out)) { PyErr_NoMemory(); return NULL; }
        out = PyMem_Malloc(cap * sizeof(*out));
        if (!out) { PyErr_NoMemory(); return NULL; }
        used = scan((const uint8_t *)text, n, out, cap);
        if (used != SIZE_MAX) break;
        PyMem_Free(out);
        if (cap == max) {
            PyErr_SetString(PyExc_SystemError, "Nova token bound exceeded");
            return NULL;
        }
        cap = cap > max/2 ? max : cap*2;
    }
    *count=used;
    return out;
}

static PyObject *item_list(const char *text, size_t n, const S_Token *out, size_t used) {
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
    return list;
}
