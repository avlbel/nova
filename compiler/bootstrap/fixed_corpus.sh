#!/usr/bin/env bash
# Called by fixed_point.sh in its private directory for one generation.
set -euo pipefail
ulimit -c 0
[[ $# == 3 && -f "$1/prefix.h" && -x "$1/step$3" ]] || exit 2
[[ $2 == gcc || $2 == clang ]] && [[ $3 =~ ^[123]$ ]] || exit 2
cd "$1"
cc=$2
step=$3
exe=./step$step
flags=(-std=c11 -O2 -pedantic-errors)
if [[ ${B5_SANITIZE:-0} == 1 ]]; then
    flags+=(-fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer -no-pie)
    if [[ $cc == clang && -n ${CLANG_SAN_RESOURCE:-} ]]; then
        flags+=(-resource-dir "$CLANG_SAN_RESOURCE")
    fi
    printf 'ASan/UBSan %s step %s examples only\n' "$cc" "$step"
fi

cat > signed.nova <<'NOVA'
fn divrem(a:i32,b:i32,quotient:bool)->i32{
    if quotient {
        return a/b
    }
    return a%b
}
fn multiple(a:i32,b:i32)->bool{
    return b!=0 && divrem(a,b,false)==0
}
NOVA
cat > signed.h <<'C'
#include <assert.h>
int main(int argc,char **argv){
    if(argc>1){
        switch(argv[1][0]){
        case 'd': fn_divrem(INT32_MIN,0,true); break;
        case 'q': fn_divrem(INT32_MIN,-1,true); break;
        case 'r': fn_multiple(INT32_MIN,-1); break;
        }
        return 2;
    }
    for(int a=-128;a<=128;a++){
        assert(!fn_multiple(a,0));
        for(int b=-16;b<=16;b++) if(b){
            int q=fn_divrem(a,b,true), r=fn_divrem(a,b,false);
            assert(q==a/b && r==a-q*b && fn_multiple(a,b)==(r==0));
        }
    }
    assert(fn_divrem(INT32_MIN,1,true)==INT32_MIN);
    assert(fn_divrem(INT32_MAX,-1,true)==-INT32_MAX);
    return 0;
}
C
cat > width.nova <<'NOVA'
fn width(s:String,i:usize,j:usize)->usize{
    let t=s.slice_bytes(i,j)
    return 10*t.len+t.byte_len
}
NOVA
cat > width.h <<'C'
#include <assert.h>
int main(int argc,char **argv){
    const uint8_t bytes[]={0,0xc3,0xa9,0xe2,0x82,0xac,0xf0,0x9f,0x99,0x82};
    NString s={bytes,sizeof(bytes)};
    if(argc>1){
        switch(argv[1][0]){
        case 'r': fn_width(s,2,SIZE_MAX); break;
        case 'l': fn_width(s,5,3); break;
        case 'u': fn_width(s,2,6); break;
        case 'v': fn_width(s,0,9); break;
        }
        return 2;
    }
    size_t offsets[]={0,1,3,6,10};
    for(size_t i=0;i<5;i++) for(size_t j=i;j<5;j++){
        size_t a=offsets[i], b=offsets[j];
        assert(fn_width(s,a,b)==10*(j-i)+b-a);
    }
    assert(fn_width((NString){NULL,0},0,0)==0);
    return 0;
}
C
cat > frame.nova <<'NOVA'
fn extend(a:&mut Array<usize>,i:usize,n:usize){
    a.push(a[i]+n)
}
fn advance(a:&mut Array<usize>,i:usize,n:usize)->usize{
    extend(&mut a,i,n)
    a[0]=a[a.len-1]
    return a.len
}
NOVA
cat > frame.h <<'C'
#include <assert.h>
int main(int argc,char **argv){
    for(size_t n=1;n<=4;n++) for(size_t i=0;i<n;i++){
        size_t cells[]={77,13,22,31,40,49,58,99};
        NStack s={cells,1,1,n+2};
        Array_0_usize a={enter_frame(&s),n,cells+1};
        s.top+=n;
        if(argc>1){
            s.capacity=s.top;
            switch(argv[1][0]){
            case 'i': fn_advance(&a,n,1); break;
            case 'o': fn_advance(&a,0,SIZE_MAX); break;
            case 'c': fn_advance(&a,0,1); break;
            case 'f': (void)enter_frame(&s); fn_advance(&a,0,1); break;
            }
            return 2;
        }
        assert(fn_advance(&a,i,5)==n+1);
        assert(a.len==n+1 && s.top==n+2 && s.depth==2 && a.data==cells+1);
        assert(cells[0]==77 && cells[7]==99);
        for(size_t j=0;j<6;j++){
            size_t want=j==0 || j==n ? 18+9*i : 13+9*j;
            assert(cells[j+1]==want);
        }
        leave_frame(&a.frame);
        assert(s.top==1 && s.depth==1);
    }
    return 0;
}
C

trap_at() {
    local status=0
    { ./case "$1" >out 2>err || status=$?; } 2>/dev/null
    printf '%s: Nova trap: %s\n' "$2" "$3" >want
    test "$status" -eq 134 && test ! -s out || exit 1
    cmp want err
}
refuse() {
    local status=0
    "$exe" "$@" >out 2>err || status=$?
    test "$status" -eq 2 && test ! -s out && test ! -s err || exit 1
}
for name in signed width frame; do
    code="$name-$step.c"
    "$exe" < "$name.nova" > "$code" 2>err
    test -s "$code" && test ! -s err || exit 1
    if ((step>1)); then cmp "$name-1.c" "$code"; fi
    size=$(wc -c < "$code")
    "$exe" "$size" < "$name.nova" > out
    cmp "$code" out
    refuse "$((size-1))" < "$name.nova"
    cat "$name.nova" > bad
    echo 'fn bad()->bool{return 0}' >> bad
    refuse < bad
    cat prefix.h "$code" "$name.h" > case.c
    "$cc" "${flags[@]}" case.c -o case
    ./case >out 2>err
    test ! -s out && test ! -s err || exit 1
    case "$name" in
        signed)
            trap_at d 3:16 'zero divisor'
            trap_at q 3:16 overflow
            trap_at r 5:12 overflow
            ;;
        width)
            trap_at r 2:11 'string slice bounds'
            trap_at l 2:11 'string slice bounds'
            trap_at u 2:11 'UTF-8 boundary'
            trap_at v 2:11 'UTF-8 boundary'
            ;;
        frame)
            trap_at i 2:12 'index out of range'
            trap_at o 2:12 overflow
            trap_at c 2:5 'stack capacity'
            trap_at f 2:5 'covered stack frame'
            ;;
    esac
done
# Same source at the exact limit and one byte over it.
cp signed.nova large
printf '%*s' "$((131072-$(wc -c < large)))" '' >>large
"$exe" <large >out
cmp "signed-$step.c" out
printf ' ' >>large
refuse <large
printf '%s step %s ok\n' "$cc" "$step"
sha256sum "signed-$step.c" "width-$step.c" "frame-$step.c"
