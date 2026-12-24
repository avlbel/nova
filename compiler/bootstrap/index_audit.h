/* Private test oracle for the index. Reconstruct the root at each use by
   propagating declaration tokens on the bound AST, without reading Origin.
   Compare each link with a forward scan, never with a second monotone stack. */
#ifdef NDEBUG
#error Assertions required in the research driver
#endif

static void audit_links(Array_0_Stmt stmts, Array_0_Expr nodes, Array_0_usize targets,
                        Array_0_Path paths, Array_0_RankEntry ranks, Array_0_UseLink links) {
    const size_t n=stmts.len;
    if (!links.len) return;
    assert(paths.len==n && ranks.len==n && links.len==n);
    size_t *owner=storage(targets.len,sizeof(size_t));
    size_t *events=storage(n,sizeof(size_t));
    size_t first=0;
    for (size_t i=0;i<n;++i) {
        S_Stmt s=stmts.data[i];
        S_Expr base=nodes.data[first];
        size_t source=0;
        if (s.f_kind!=5 && base.f_kind==4) {
            assert(targets.data[base.f_at]);
            source=targets.data[base.f_at]-1;
            if (paths.data[i].f_seen==1) events[i]=owner[source];
        }
        if (s.f_kind==1 || s.f_kind==2) {
            size_t dest=s.f_at+1;
            if (base.f_kind==7) owner[dest]=dest;
            else if (source && owner[source]) {
                bool moved=s.f_one==first+1 && owner[source]==source;
                owner[dest]=moved?dest:owner[source];
                assert(paths.data[i].f_take==moved);
            }
        }
        first=s.f_one;
    }
    for (size_t i=0;i<n;++i) {
        size_t next=n,greater=n;
        if (events[i]) {
            for (size_t j=i+1;j<n;++j) if (events[j]==events[i]) {
                if (next==n) next=j;
                if (ranks.data[j].f_mirror>ranks.data[i].f_mirror) {
                    greater=j;
                    break;
                }
            }
        }
        assert(links.data[i].f_next==next && links.data[i].f_greater==greater);
    }
    free(events);
    free(owner);
}
