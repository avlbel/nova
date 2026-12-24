/* Private B4 probe. Send only the source and capacity bounds. */
#include "probe_arrays.h"
#ifdef CHECK_UNIT
#include "unit_audit.h"
#elif defined(CHECK_INDEX)
#include "index_audit.h"
#elif defined(CHECK_SPAN)
#include "span_audit.h"
#endif

int main(void) {
#if defined(CHECK_SPAN) || defined(CHECK_MOVES)
    size_t input[7];
#elif defined(CHECK_PATHS)
    size_t input[6];
#elif defined(CHECK_FLOW)
    size_t input[5];
#else
    size_t input[3];
#endif
    while (fread(input,1,sizeof(input),stdin)==sizeof(input)) {
        const size_t n=input[0],lim=input[1],space=input[2];
        assert(n<1u<<24 && lim<=n+2 && space<=n+2);
        uint8_t *bytes=storage(n,1);
        assert(fread(bytes,1,n,stdin)==n);
        NString text={bytes,n};
        ARRAY(tokens, Token, S_Token, n+2);
        assert(fn_scan(text,&tokens,n+2));
        const size_t size=tokens.len;
        ARRAY(codes, usize, size_t, size);
        ARRAY(slots, usize, size_t, size);
        assert(fn_index_names(text,&tokens,&codes,&slots,size,size));
        ARRAY(heads, Header, S_Header, size);
        ARRAY(fields, Field, S_Field, size);
        ARRAY(local, usize, size_t, size);
        ARRAY(stmts, Stmt, S_Stmt, size);
        ARRAY(nodes, Expr, S_Expr, size);
        ARRAY(stack, Pending, S_Pending, size);
        S_Budget budget={size,size,size};
        S_BodyBudget cap={size,size,size};
        S_Step parsed=fn_parse_file(text,&tokens,&codes,&heads,&fields,&slots,&local,
                                    &stmts,&nodes,&stack,budget,cap);
        RELEASE(stack);
        ARRAY(targets, usize, size_t, size);
        ARRAY(work, Active, S_Active, space);
        S_Step b=parsed;
        if (!parsed.f_status)
            b=fn_bind_names(text,&tokens,&codes,&heads,&fields,&slots,&local,
                            &stmts,&nodes,&targets,&work,size,space);
        ARRAY(roots, Origin, S_Origin, lim);
#if defined(CHECK_PRECEDENCE) || defined(CHECK_FLOW)
        ARRAY(atoms, usize, size_t, lim);
        /* Codes 10 and 11 belong only to the probe, before the observer. */
        S_RefDecision out={0};
        if (b.f_status) out.f_kind=parsed.f_status?10:11;
#ifdef CHECK_FLOW
        const size_t levels=input[3],room=input[4];
        assert(levels<=n+2 && room<=n+2);
        ARRAY(sources, usize, size_t, room);
#ifdef CHECK_PATHS
        ARRAY(frames, Path, S_Path, levels);
        S_PathBudget limits={lim,levels,input[5],room};
#ifdef CHECK_UNIT
        ARRAY(ranks, RankEntry, S_RankEntry, levels);
        ARRAY(links, UseLink, S_UseLink, levels);
        if (!b.f_status) {
            out=fn_unit_flow(text,&tokens,&heads,&fields,&stmts,&nodes,
                             &targets,&roots,&atoms,&frames,&ranks,&links,&sources,limits);
            if (out.f_kind && out.f_kind!=9) audit_layout(stmts,frames);
        }
        RELEASE(links);
        RELEASE(ranks);
        assert((out.f_kind==12)==(sources.len!=0));
#else
#if defined(CHECK_INDEX) || defined(CHECK_SPAN)
        ARRAY(ranks, RankEntry, S_RankEntry, levels);
#ifdef CHECK_SPAN
        const size_t span_space=input[6];
        assert(span_space<=2*(n+2));
        ARRAY(order, SpanRow, S_SpanRow, levels);
        ARRAY(tree, SpanMin, S_SpanMin, span_space);
        if (!b.f_status) {
            out=fn_span_flow(text,&tokens,&heads,&fields,&stmts,&nodes,
                             &targets,&roots,&atoms,&frames,&ranks,&order,&tree,
                             &sources,limits,span_space);
            if (out.f_kind && out.f_kind!=9)
                audit_span(&stmts,&targets,&roots,&frames,&order);
#else
        ARRAY(links, UseLink, S_UseLink, levels);
        if (!b.f_status) {
            out=fn_indexed_flow(text,&tokens,&heads,&fields,&stmts,&nodes,
                                &targets,&roots,&atoms,&frames,&ranks,&links,&sources,limits);
            audit_links(stmts,nodes,targets,frames,ranks,links);
#endif
            ARRAY(control, Path, S_Path, levels);
            ARRAY(expected, usize, size_t, room);
            S_RefDecision prior=fn_path_flow(text,&tokens,&heads,&fields,&stmts,&nodes,
                                            &targets,&roots,&atoms,&control,&expected,limits);
#ifdef CHECK_SPAN
            /* The new reserve is per group, not per suffix. On shortened
               requests the two methods can exhaust space independently. */
            if (limits.f_visits>=16*size && span_space>=2*stmts.len && prior.f_kind!=9)
                assert(out.f_kind!=9);
            if (prior.f_kind!=9 && out.f_kind!=9) {
#else
            if (prior.f_kind!=9) {
#endif
                assert(out.f_kind==prior.f_kind && out.f_at==prior.f_at);
                assert(out.f_want==prior.f_want && out.f_got==prior.f_got);
                assert(expected.len==sources.len);
                for (size_t i=0;i<sources.len;++i) assert(sources.data[i]==expected.data[i]);
            }
            RELEASE(expected);
            RELEASE(control);
        }
#ifdef CHECK_SPAN
        RELEASE(tree);
        RELEASE(order);
#else
        RELEASE(links);
#endif
        RELEASE(ranks);
#else
        if (!b.f_status)
            out=fn_path_flow(text,&tokens,&heads,&fields,&stmts,&nodes,
                             &targets,&roots,&atoms,&frames,&sources,limits);
#endif
        assert((out.f_kind==1 || out.f_kind==12 || out.f_kind==13)==(sources.len!=0));
#endif
#elif defined(CHECK_RECORD_ROOTS)
        assert(levels==0);
        if (!b.f_status)
            out=fn_record_roots(text,&tokens,&codes,&heads,&fields,&stmts,&nodes,
                                &targets,&roots,&atoms,&sources,lim,room);
        assert((out.f_kind==1)==(sources.len!=0));
#elif defined(CHECK_SUBSTITUTE)
        assert(levels==0);
        if (!b.f_status)
            out=fn_substitute_call(text,&tokens,&heads,&fields,&stmts,&nodes,
                                   &targets,&roots,&atoms,&sources,lim,room);
        assert((out.f_kind==1)==(sources.len!=0));
#elif defined(CHECK_MOVES)
        const size_t entries=input[5],visits=input[6];
        assert(entries<=n+2);
        ARRAY(events, Transfer, S_Transfer, entries);
        ARRAY(frames, TransferBranch, S_TransferBranch, levels);
        S_TransferBudget budget_moves={lim,levels,entries,visits,room};
        if (!b.f_status)
            out=fn_transfer_flow(text,&tokens,&heads,&fields,&stmts,&nodes,
                                 &targets,&roots,&atoms,&frames,&events,&sources,budget_moves);
        RELEASE(events);
        assert((out.f_kind==1 || out.f_kind==12)==(sources.len!=0));
#else
        ARRAY(frames, RefBranch, S_RefBranch, levels);
        if (!b.f_status)
            out=fn_ref_flow(text,&tokens,&heads,&fields,&stmts,&nodes,
                            &targets,&roots,&atoms,&frames,&sources,lim,levels,room);
        assert((out.f_kind==1)==(sources.len!=0));
#endif
        size_t row[]={out.f_kind,out.f_at,out.f_want,out.f_got,sources.len};
#if !defined(CHECK_SUBSTITUTE) && !defined(CHECK_RECORD_ROOTS)
        RELEASE(frames);
#endif
#else
        else out=fn_ref_first(text,&tokens,&heads,&fields,&stmts,&nodes,
                              &targets,&roots,&atoms,lim);
        size_t row[]={out.f_kind,out.f_at,out.f_want,out.f_got};
#endif
        RELEASE(atoms);
#else
        assert(b.f_status==0);
        S_Origin out=fn_return_origin(text,&tokens,&heads,&fields,&stmts,&nodes,
                                      &targets,&roots,lim);
        size_t row[]={out.f_kind,out.f_name,out.f_at};
#endif
        assert(fwrite(row,sizeof(row),1,stdout)==1);
#ifdef CHECK_FLOW
        assert(fwrite(sources.data,sizeof(size_t),sources.len,stdout)==sources.len);
        RELEASE(sources);
#endif
        RELEASE(roots);
        RELEASE(work);
        RELEASE(targets);
        RELEASE(nodes);
        RELEASE(stmts);
        RELEASE(local);
        RELEASE(fields);
        RELEASE(heads);
        RELEASE(slots);
        RELEASE(codes);
        RELEASE(tokens);
        free(bytes);
    }
    return ferror(stdin) || fflush(stdout);
}
