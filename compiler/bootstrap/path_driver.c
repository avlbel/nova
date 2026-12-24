/* Only a profile refusal may enter the second pass. Keep the two
   visit budgets independent and release the extra workspace here. */
#include "probe_arrays.h"

static S_RefDecision path_analyze(
    NString text, Array_0_Token *tokens, Array_0_Header *heads,
    Array_0_Field *fields, Array_0_Stmt *stmts, Array_0_Expr *nodes,
    Array_0_usize *targets, Array_0_Origin *roots, Array_0_usize *atoms,
    Array_0_TransferBranch *frames, Array_0_Transfer *events,
    Array_0_usize *payload, S_TransferBudget limits
) {
    S_RefDecision d=fn_loan_flow(text,tokens,heads,fields,stmts,nodes,
                              targets,roots,atoms,frames,events,payload,limits);
    if (d.f_kind) return d;
    ARRAY(paths, Path, S_Path, stmts->len);
    S_PathBudget budget={limits.f_tables,stmts->len,limits.f_visits,limits.f_output};
    ARRAY(ranks, RankEntry, S_RankEntry, stmts->len);
    if (heads->len==1 && !heads->data[0].f_result) {
        /* Neither earlier profile populates the tables without a result type. */
        ARRAY(links, UseLink, S_UseLink, stmts->len);
        d=fn_unit_flow(text,tokens,heads,fields,stmts,nodes,targets,roots,atoms,
                       &paths,&ranks,&links,payload,budget);
        RELEASE(links);
    } else {
        /* At most one event per statement, two slots per event. */
        ARRAY(order, SpanRow, S_SpanRow, stmts->len);
        ARRAY(tree, SpanMin, S_SpanMin, 2*stmts->len);
        d=fn_span_flow(text,tokens,heads,fields,stmts,nodes,targets,roots,atoms,
                       &paths,&ranks,&order,&tree,payload,budget,2*stmts->len);
        RELEASE(tree);
        RELEASE(order);
    }
    RELEASE(ranks);
    RELEASE(paths);
    return d;
}

#define REF_ANALYZE path_analyze
#define REF_REPORT fn_report_loan
#include "refs_driver.c"
