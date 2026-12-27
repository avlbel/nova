#!/usr/bin/env bash
# Functional acceptance of the B4 installer. Supply six existing direct builds.
set -euo pipefail
export LC_ALL=C
kits=$(realpath -e -- "$1")
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
base="$work/moved here"
tools="$base/bin"
mkdir -p "$tools" "$base/src/bootstrap"
cp ../runtime01.h "$base/src/"
cp *.nova emit_driver.c native_check_driver.c bridge.c probe_arrays.h emit_diagnostics.h \
    emit_runtime.h views_runtime.h arithmetic_runtime.h *_sources.sh build_b4.sh \
    variant_chain.sh pack_owner.sh c11.sh "$base/src/bootstrap/"
for tool in bash basename cat clang cmp cp dirname gcc ld as mkdir mktemp mv realpath rm sha256sum awk; do
    ln -s "$(command -v "$tool")" "$tools/$tool"
done
isolated() (
    export PATH="$tools"
    if command -v python3 || command -v git; then exit 1; fi
    cd "$base/src/bootstrap" || exit 1
    bash build_b4.sh "$@"
)
same() (
    local a=$1 b=$2
    diff -qr "$a" "$b"
    for path in "$a"/*; do
        dst="$b/${path##*/}"
        [[ -f $dst && ! -L $dst ]]
        [[ ( -x $path && -x $dst ) || ( ! -x $path && ! -x $dst ) ]]
    done
    cd "$b"
    sha256sum --strict --quiet --check SHA256SUMS
)
refuse() {
    local rc=0 name=$1
    shift
    "$@" "$base/result" > "$work/out" 2> "$work/err" || rc=$?
    [[ $rc != 0 && ! -e "$base/result" && ! -L "$base/result" ]]
    if compgen -G "$base/.nova-*" >/dev/null; then exit 1; fi
    echo "refused $name"
}
for cc in gcc clang; do
    other=gcc
    if [[ $cc == gcc ]]; then other=clang; fi
    old="$base/default $cc"
    bash build_b4.sh --cc "$cc" "$old"
    same "$kits/base-$cc" "$old"
    for profile in base owner counter; do
        key=$profile-$cc
        kit="$kits/$key"
        if [[ $profile != base ]]; then
            bash "build_$profile.sh" --cc "$cc" "$old" "$base/old $key"
            same "$kit" "$base/old $key"
        fi
        for source in "base-$cc" "$profile-$other"; do
            dst="$base/from $source to $key"
            isolated --cc "$cc" --seed "$kits/$source/emit" --profile "$profile" "$dst"
            mv "$dst" "$dst moved"
            same "$kit" "$dst moved"
        done
        echo "match $key $(sha256sum < "$kit/SHA256SUMS" | cut -d' ' -f1)"
    done
done
refuse unknown isolated --profile other
refuse repeated isolated --profile counter --profile owner
refuse missing isolated --profile counter
refuse empty isolated --profile counter --seed /bin/true
refuse failed isolated --profile owner --seed /bin/false
refuse different isolated --profile owner --seed "$kits/counter-gcc/emit"
grep -q 'differ' "$work/out"
printf 'changed\n' >> "$base/default gcc/prefix.h"
refuse prefix bash build_counter.sh "$base/default gcc"
grep -q 'differ' "$work/out"
# Only the final compilation of check fails, after both fixed point tests.
mv "$tools/gcc" "$tools/actual-gcc"
cat > "$tools/gcc" <<'STUB'
#!/usr/bin/env bash
for arg in "$@"; do
    if [[ $arg == native_check_driver.c ]]; then echo late >&2; exit 23; fi
done
exec actual-gcc "$@"
STUB
chmod +x "$tools/gcc"
refuse late isolated --profile counter --seed "$kits/counter-clang/emit"
grep -qx 'late' "$work/err"
echo verified
