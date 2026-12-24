/* Private oracle. At most eight statements. A row is kind, other, finish,
   flipped index, and a bit set containing itself and all later co-visits. */
#include "probe_arrays.h"

#ifdef NDEBUG
#error Assertions required in the research driver
#endif

int main(void) {
    size_t cases=0, pairs=0, reached=0;
    size_t without_order=0, without_bound=0, without_entry=0;
    int count;
    while ((count=getchar())!=EOF) {
        assert(count<=8);
        size_t n=(size_t)count;
        uint8_t rows[8][5];
        assert(fread(rows,5,n,stdin)==n);
        ARRAY(stmts, Stmt, S_Stmt, n);
        ARRAY(paths, Path, S_Path, n);
        ARRAY(index, RankEntry, S_RankEntry, n);
        for (size_t i=0;i<n;++i) {
            assert(i<rows[i][1] && rows[i][1]<=rows[i][2] && rows[i][2]<=n);
            stmts.data[i]=(S_Stmt){.f_kind=rows[i][0],.f_one=i+1,
                                  .f_other=rows[i][1],.f_finish=rows[i][2]};
        }
        stmts.len=stmts_stack.top=n;
        assert(fn_path_layout(&stmts,&paths) && paths.len==n);
        if (n) {
            assert(!fn_rank_table(&stmts,&paths,&index,n-1) && index.len==0);
            paths.data[0].f_seen=1;
        }
        for (size_t i=0;i<n;++i) {
            if (paths.data[i].f_seen==1) fn_path_step(&paths,i,stmts.data[i],1);
        }
        assert(fn_rank_table(&stmts,&paths,&index,n) && index.len==n);
        for (size_t i=0;i<n;++i) {
            const size_t mask=rows[i][4];
            const bool active=paths.data[i].f_seen==1;
            const size_t mirror=index.data[i].f_mirror;
            const size_t last=index.data[i].f_last;
            assert(mirror==rows[i][3] && active==((mask>>i)&1));
            assert(i<=last && last<n);
            if (active) assert((mask>>last)==1);
            for (size_t j=0;j<n;++j) {
                bool answer=i<j && ((mask>>j)&1);
                bool after=fn_rank_after(&paths,&index,i,j);
                if (after!=answer) {
                    fprintf(stderr,"case %zu pair %zu %zu\n",cases,i,j);
                    return 1;
                }
                bool entry=active && paths.data[j].f_seen==1;
                bool order=mirror<index.data[j].f_mirror;
                if (i<j && !answer) {
                    without_order+=entry && j<=last;
                    without_bound+=entry && order;
                    without_entry+=order && j<=last;
                }
                reached+=after;
                ++pairs;
            }
        }
        RELEASE(index);
        RELEASE(paths);
        RELEASE(stmts);
        ++cases;
    }
    assert(!ferror(stdin));
    printf("cases %zu pairs %zu reached %zu\n",cases,pairs,reached);
    printf("extra without order %zu bound %zu entry %zu\n",without_order,without_bound,without_entry);
    return fflush(stdout)!=0;
}
