/* Every reached transfer, even after the first error. The suffix oracle
   uses no ranks or range tree. Its per-transfer stamps need a private copy. */
#ifdef NDEBUG
#error Assertions required in the research driver
#endif

static void audit_span(Array_0_Stmt *stmts, Array_0_usize *targets,
                       Array_0_Origin *roots, Array_0_Path *paths, Array_0_SpanRow *rows) {
    size_t n=stmts->len;
    assert(paths->len==n && rows->len==n);
    ARRAY(copy, Path, S_Path, n);
    for (size_t i=0;i<n;++i) {
        copy.data[i]=paths->data[i];
        copy.data[i].f_hit=n;
    }
    copy.len=copy_stack.top=n;
    for (size_t i=0;i<n;++i) {
        if (paths->data[i].f_seen==1 && paths->data[i].f_take) {
            size_t best=fn_path_conflict(stmts,targets,roots,&copy,i);
            assert(rows->data[i].f_best==best);
            assert(paths->data[i].f_hit==copy.data[i].f_hit);
        }
    }
    RELEASE(copy);
}
