#!/usr/bin/env bash
# Run from a checkout. Kits and the reduced rebuild tree live only under work.
set -euo pipefail
ulimit -c 0
export LC_ALL=C
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
base="$work/path with spaces"
mkdir "$base"
fail() {
    echo "$*" >&2
    exit 1
}
refuse() {
    local rc=0
    "$@" > "$work/out" 2> "$work/err" || rc=$?
    [[ $rc != 0 && ! -s "$work/out" ]] || fail "expected refusal $*"
}
check_kit() {
    local kit=$1 cc=$2
    (cd "$kit" && sha256sum --check --strict SHA256SUMS)
    bash "$kit/c11.sh" --diagnostics=json < "$work/probe.nova" > "$work/lib.c" 2> "$work/success"
    test ! -s "$work/success"
    "$kit/emit" < "$work/probe.nova" > "$work/body"
    cat "$kit/prefix.h" "$work/body" | cmp - "$work/lib.c"
    cat "$work/lib.c" "$work/oracle.h" > "$work/case.c"
    local flags=(-std=c11 -O2 -pedantic-errors)
    if [[ ${B5_SANITIZE:-0} == 1 ]]; then
        flags+=(-fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer -no-pie)
        if [[ $cc == clang && -n ${CLANG_SAN_RESOURCE:-} ]]; then
            flags+=(-resource-dir "$CLANG_SAN_RESOURCE")
        fi
    fi
    "$cc" "${flags[@]}" "$work/case.c" -o "$work/probe"
    "$work/probe" > "$work/out" 2> "$work/err"
    test ! -s "$work/out" && test ! -s "$work/err" || exit 1
    local status=0
    { "$work/probe" full > "$work/out" 2> "$work/err" || status=$?; } 2>/dev/null
    test "$status" = 134
    test ! -s "$work/out"
    printf '3:9: Nova trap: stack capacity\n' | cmp - "$work/err"
    local length
    length=$(wc -c < "$work/body")
    bash "$kit/c11.sh" --capacity="$length" < "$work/probe.nova" | cmp - "$work/lib.c"
    refuse bash "$kit/c11.sh" --diagnostics=json --capacity="$((length-1))" < "$work/probe.nova"
    grep -q '"code":"B4_EMIT"' "$work/err"
    refuse bash "$kit/c11.sh" --diagnostics=json --capacity=4194561 < "$work/probe.nova"
    grep -q '"reason":"arguments"' "$work/err"
    for bad in --capacity= --capacity=-1 --capacity=+3 --capacity=0x40 --capacity=--diagnostics=json; do
        refuse bash "$kit/c11.sh" "$bad" < "$work/probe.nova"
    done
    refuse bash "$kit/c11.sh" 7 < "$work/probe.nova"
    local reason
    for reason in E_SYNTAX B4_PROFILE B4_BORROW B4_INPUT;do
        refuse bash "$kit/c11.sh" < "$work/$reason"
        test ! -s "$work/err"
        status=0
        bash "$kit/c11.sh" --diagnostics=json < "$work/$reason" > "$work/out" 2> "$work/err" || status=$?
        [[ $status == 2 && ! -s "$work/out" ]]
        grep -Fq "{\"code\":\"$reason\"," "$work/err"
        status=0
        "$kit/emit" --diagnostics=json < "$work/$reason" > "$work/out" 2> "$work/control" || status=$?
        test "$status" = 2
        cmp "$work/control" "$work/err"
    done
    echo "$cc library ok"
}
cat > "$work/probe.nova" <<'NOVA'
fn collect(a:&mut Array<usize>,i:usize)->usize{
    if i<a.len && a[i]!=0 {
        a.push(a[i]+1)
    }
    return a.len
}
NOVA
cat > "$work/oracle.h" <<'C'
#include <assert.h>
int main(int argc,char **argv){
    size_t cells[5]={91,0,9,13,72};
    NStack s={cells,1,1,argc>1?3:4};
    Array_0_usize a={enter_frame(&s),2,cells+1};
    s.top+=2;
    assert(fn_collect(&a,SIZE_MAX)==2 && fn_collect(&a,0)==2);
    assert(fn_collect(&a,1)==3 && a.len==3 && s.top==4);
    assert(cells[0]==91 && cells[1]==0 && cells[2]==9 && cells[3]==10 && cells[4]==72);
    leave_frame(&a.frame);
    assert(s.top==1 && s.depth==1);
    return 0;
}
C
printf 'fn f(' > "$work/E_SYNTAX"
printf 'fn keep(x:&i32)->&i32{return x}' > "$work/B4_PROFILE"
printf 'fn f(a:&mut Array<usize>){a.push(g(&mut a))}\nfn g(a:&mut Array<usize>)->usize{return a.len}' > "$work/B4_BORROW"
printf '\355\240\200' > "$work/B4_INPUT"

# Only the compiler sources and build scripts are available for the next build.
mkdir -p "$base/src/bootstrap" "$base/bin"
cp ../runtime01.h "$base/src/"
cp *.nova emit_driver.c bridge.c probe_arrays.h emit_diagnostics.h \
    emit_runtime.h views_runtime.h arithmetic_runtime.h \
    b4_sources.sh build_b4.sh c11.sh "$base/src/bootstrap/"
for tool in bash basename cat cc clang cmp cp dirname gcc ld as mkdir mktemp mv realpath rm sha256sum; do
    ln -s "$(command -v "$tool")" "$base/bin/$tool"
done
without_python() {
    (export PATH="$base/bin"
     if command -v python3 || command -v git; then exit 1;fi
     cd "$base/src/bootstrap" || exit 1
     bash build_b4.sh "$@")
}
for cc in gcc clang; do
    dst="$base/kit $cc"
    bash build_b4.sh --cc "$cc" "$dst"
    mv "$dst" "$dst moved"
    check_kit "$dst moved" "$cc"
    refuse bash build_b4.sh "$dst moved"
    without_python --seed "$dst moved/emit" --cc "$cc" "$dst"
    cmp "$dst moved/SHA256SUMS" "$dst/SHA256SUMS"
    cmp "$dst moved/emit" "$dst/emit"
    check_kit "$dst" "$cc"
done
without_python --cc clang --seed "$base/kit gcc/emit" "$base/from gcc"
cmp "$base/from gcc/emit" "$base/kit clang/emit"
refuse without_python --cc gcc "$base/missing seed"
refuse without_python --seed /bin/false "$base/rejected"
refuse without_python --seed /bin/true "$base/empty"
# A valid but different C body must trip the cross-generation comparison.
cat > "$base/altered" <<'SH'
#!/usr/bin/env bash
printf ' '
exec "$(dirname "$0")/kit gcc/emit"
SH
chmod +x "$base/altered"
refuse without_python --seed "$base/altered" "$base/mismatch"
grep -q 'differ' "$work/err" || { cat "$work/err" >&2; exit 1; }
refuse without_python --cc unknown "$base/unknown"
ln -s "$base/lost" "$base/link"
refuse without_python --seed "$base/kit gcc/emit" "$base/link"
for name in 'missing seed' rejected empty mismatch unknown lost; do
    test ! -e "$base/$name" && test ! -L "$base/$name" || exit 1
done
test -L "$base/link"
echo "cross rebuild and refusals ok"
