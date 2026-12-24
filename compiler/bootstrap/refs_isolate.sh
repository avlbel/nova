#!/usr/bin/env bash
# Build from only the declared sources, without Python or Git in PATH.
set -euo pipefail
mode=()
if [[ ${1-} == --paths ]]; then
    mode=(--paths)
    shift
fi
[[ $# == 2 ]]
gcc_kit=$(realpath -e -- "$1")
clang_kit=$(realpath -e -- "$2")
cd "$(dirname -- "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
base="$work/path with spaces"
mkdir -p "$base/src" "$base/bin"
cp lexer.nova names.nova fields.nova headers.nova literals.nova expr.nova \
    program.nova bind.nova origin.nova precedence.nova flow.nova moves.nova report_ref.nova \
    refs_driver.c bridge.c probe_arrays.h build_refs.sh "$base/src/"
if [[ ${#mode[@]} != 0 ]]; then
    cp loan.nova paths.nova rank.nova indexed.nova span.nova unit_moves.nova substitute.nova record_roots.nova report_paths.nova path_driver.c "$base/src/"
fi
for tool in bash basename cat clang cp dirname gcc ld as ln mktemp realpath rm; do
    ln -s "$(command -v "$tool")" "$base/bin/$tool"
done
isolated() {
    (export PATH="$base/bin"
     if command -v python3 || command -v git; then exit 1;fi
     cd "$base/src" || exit 1
     bash build_refs.sh "${mode[@]}" "$@")
}
refuse() {
    local rc=0
    isolated "$@" > "$work/out" 2> "$work/err" || rc=$?
    [[ $rc != 0 && ! -s "$work/out" ]]
}
for cc in gcc clang; do
    dst="$base/refs $cc"
    isolated --cc "$cc" "$gcc_kit" "$dst"
    isolated --cc "$cc" "$clang_kit" "$dst again"
    cmp "$dst" "$dst again"
    refuse --cc "$cc" "$clang_kit" "$dst"
    cmp "$dst" "$dst again"
    mv "$dst" "$dst moved"
    answer=$(printf '%s\n' 'fn f(x:&i32)->&i32{return x}' | PATH="$base/bin" "$dst moved")
    [[ $answer == '{"prediction":{"returns_ref_from":["x"]}}' ]]
    if [[ ${#mode[@]} != 0 ]]; then
        answer=$(printf 'fn f(x:&i32)->&i32{let v=Array<i32>()\nlet r=&v[0]\nif true{let q=v}\nreturn x}\n' |
                 PATH="$base/bin" "$dst moved")
        [[ $answer == '{"prediction":{"returns_ref_from":["x"]}}' ]]
        answer=$(printf 'fn outer(v:&bool)->&bool{return pick(v)}\nfn pick(p:&bool)->&bool{return p}\n' |
                 PATH="$base/bin" "$dst moved")
        [[ $answer == '{"prediction":{"function":"outer","returns_ref_from":["v"]}}' ]]
        answer=$(printf 'struct T{}\nfn pick(p:&T)->&T{return p}\n' |
                 PATH="$base/bin" "$dst moved")
        [[ $answer == '{"prediction":{"returns_ref_from":["p"]}}' ]]
    fi
    echo "$cc cross-kit, existing target and relocation ok"
done
if [[ ${#mode[@]} != 0 ]]; then
    refuse --loans "$gcc_kit" "$base/bad"
    refuse --paths "$gcc_kit" "$base/bad"
    [[ ! -e $base/bad ]]
fi
ln -s "$work/missing" "$base/link"
refuse "$gcc_kit" "$base/link"
[[ -L $base/link && ! -e $work/missing ]]
refuse --cc bad "$gcc_kit" "$base/bad"
refuse "$work/missing" "$base/bad"
printf '%s\n' 'fn broken(' >> "$base/src/report_ref.nova"
refuse "$gcc_kit" "$base/bad"
[[ ! -e $base/bad ]]
echo "bad tool, missing kit, dangling link and invalid source refused"
