#!/usr/bin/env bash
# Build from only the declared sources, without Python or Git in PATH.
set -euo pipefail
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
for tool in bash basename cat clang cp dirname gcc ld as ln mktemp realpath rm; do
    ln -s "$(command -v "$tool")" "$base/bin/$tool"
done
isolated() {
    (export PATH="$base/bin"
     if command -v python3 || command -v git; then exit 1;fi
     cd "$base/src" || exit 1
     bash build_refs.sh "$@")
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
    echo "$cc cross-kit, existing target and relocation ok"
done
ln -s "$work/missing" "$base/link"
refuse "$gcc_kit" "$base/link"
[[ -L $base/link && ! -e $work/missing ]]
refuse --cc bad "$gcc_kit" "$base/bad"
refuse "$work/missing" "$base/bad"
printf '%s\n' 'fn broken(' >> "$base/src/report_ref.nova"
refuse "$gcc_kit" "$base/bad"
[[ ! -e $base/bad ]]
echo "bad tool, missing kit, dangling link and invalid source refused"
