#!/usr/bin/env bash
# Independent B5 probe for the bounded stdin compiler on Linux LP64.
set -euo pipefail
ulimit -c 0
if (( $# > 1 )) || { (( $# )) && [[ $1 != --corpus && $1 != --admission && $1 != --diagnostics ]]; }; then
    echo 'usage: bash fixed_point.sh [--corpus|--admission|--diagnostics]' >&2
    exit 2
fi
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
if [[ ${1:-} == --admission ]]; then
    python3 -S fixed_admission.py "$work/admission"
elif [[ ${1:-} == --diagnostics ]]; then
    python3 -S fixed_diagnostics.py "$work/diagnostics"
fi
cat lexer.nova names.nova fields.nova headers.nova literals.nova expr.nova \
    program.nova bind.nova order.nova > "$work/parser.nova"
cat "$work/parser.nova" signature.nova projection.nova locals.nova scalar.nova \
    emit.nova arithmetic.nova > "$work/generator.nova"
cat ../runtime01.h emit_runtime.h arithmetic_runtime.h views_runtime.h > "$work/prefix.h"

cat > "$work/counter.nova" <<'NOVA'
struct Row { n:usize
enabled:bool }
fn count(rows:&mut Array<Row>,i:usize,j:usize)->usize{
    if i<rows.len && rows[i].enabled {
        inc(&mut rows,i,j)
    }
    return rows.len
}
fn inc(rows:&mut Array<Row>,i:usize,j:usize){
    rows[i].n=rows[j].n+1
}
NOVA
cat > "$work/oracle.h" <<'C'
#include <assert.h>
int main(int argc, char **argv){
    S_Row cells[]={{9,true},{41,false}};
    Array_0_Row rows={.data=cells,.len=2};
    if(argc>1){
        fn_inc(&rows,SIZE_MAX,SIZE_MAX);
        return 2;
    }
    assert(fn_count(&rows,SIZE_MAX,3)==2);
    assert(fn_count(&rows,1,3)==2);
    assert(cells[0].f_n==9 && cells[1].f_n==41);
    assert(fn_count(&rows,0,1)==2);
    assert(cells[0].f_n==42 && cells[0].f_enabled && !cells[1].f_enabled);
    assert(cells[1].f_n==41 && rows.len==2 && rows.data==cells);
    rows.len=0;
    rows.data=NULL;
    assert(fn_count(&rows,0,0)==0);
    return 0;
}
C
printf '%s\n' '10:15: Nova trap: index out of range' > "$work/trap"
flags=(-std=c11 -O2 -fPIC -DEMIT_RECORDS=1 -DEMIT_MODE=13)
for cc in gcc clang; do
    "$cc" --version | head -1
    python3 -S arithmetic_host.py "$work/step1" --cc "$cc" --places
    for step in 1 2 3; do
        if ((step>1)); then
            cat "$work/prefix.h" "$work/generator-$((step-1)).c" > "$work/lexer.c"
            "$cc" "${flags[@]}" -I "$work" emit_driver.c -o "$work/step$step"
        fi
        exe="$work/step$step"
        for module in parser generator counter; do
            output="$work/$module-$step.c"
            "$exe" < "$work/$module.nova" > "$output"
            test -s "$output"
            if ((step>1)); then
                cmp "$work/$module-1.c" "$output"
            fi
        done
        cat "$work/prefix.h" "$work/counter-$step.c" "$work/oracle.h" > "$work/check.c"
        "$cc" -std=c11 -O2 -pedantic-errors "$work/check.c" -o "$work/check"
        "$work/check"
        status=0
        { "$work/check" fail > "$work/out" 2> "$work/err" || status=$?; } 2>/dev/null
        test "$status" -eq 134 && test ! -s "$work/out" || exit 1
        cmp "$work/trap" "$work/err"
        if [[ ${1:-} == --corpus ]]; then
            bash fixed_corpus.sh "$work" "$cc" "$step"
        elif [[ ${1:-} == --admission ]]; then
            bash fixed_admission.sh "$work" "$cc" "$step"
        elif [[ ${1:-} == --diagnostics ]]; then
            bash fixed_diagnostics.sh "$work" "$cc" "$step"
        fi
        for bad in 'fn f(){missing()}' 'fn f(x:&Array<usize>){x[0]=1}' \
            'fn f()->usize{return false}' 'fn g(){g()}' 'fn f('; do
            status=0
            "$exe" > "$work/out" 2> "$work/err" <<< "$bad" || status=$?
            test "$status" -eq 2 && test ! -s "$work/out" && test ! -s "$work/err" || exit 1
        done
    done
    cmp "$work/step2" "$work/step3"
    (cd "$work" && sha256sum step2 step3 generator-3.c parser-3.c counter-3.c)
done
