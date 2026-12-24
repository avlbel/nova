/* Compare direct-child layout with the original enclosing-block stack.
   The latter requires a nonzero expression index even on return. Supply
   that field on a private structural projection. No expression is read. */
#ifdef NDEBUG
#error Assertions required in the research driver
#endif

static void audit_layout(Array_0_Stmt stmts, Array_0_Path paths) {
    size_t n=stmts.len;
    ARRAY(shape, Stmt, S_Stmt, n);
    ARRAY(expected, Path, S_Path, n);
    for (size_t i=0;i<n;++i) {
        shape.data[i]=stmts.data[i];
        if (shape.data[i].f_kind==6) shape.data[i].f_one=i+1;
    }
    shape.len=shape_stack.top=n;
    assert(fn_path_layout(&shape,&expected) && expected.len==n && paths.len==n);
    for (size_t i=0;i<n;++i) {
        S_Path a=expected.data[i],b=paths.data[i];
        assert(a.f_parent==b.f_parent && a.f_next==b.f_next);
        assert(a.f_stop==b.f_stop && a.f_tail==b.f_tail);
    }
    RELEASE(expected);
    RELEASE(shape);
}
