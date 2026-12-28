#!/usr/bin/env bash
# Four trusted ordinary owner/counter kits with check-series. Run beside build_b4.sh.
set -euo pipefail
export LC_ALL=C PYTHONDONTWRITEBYTECODE=1
[[ $# == 1 ]] || { echo 'usage: bash split_install.sh KITS' >&2; exit 2; }
kits=$(realpath -e -- "$1")
cd "$(dirname -- "$0")"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
tmp=$(realpath -- "$tmp")
base="$tmp/moved here"
tools="$base/bin"
src="$base/bootstrap"
dst="$base/new kit"
out="$tmp/out"
err="$tmp/err"
mkdir -p "$src" "$tools"
cp ../runtime01.h "$base/"
cp *.nova emit_driver.c native_check_driver.c series_check.c bridge.c probe_arrays.h \
    emit_diagnostics.h emit_runtime.h views_runtime.h arithmetic_runtime.h *_sources.sh \
    build_b4.sh variant_chain.sh pack_owner.sh c11.sh split_body.c "$src/"
for tool in bash basename cat clang cmp cp dirname gcc ld as mkdir mktemp mv realpath rm sha256sum awk; do
    ln -s "$(type -P "$tool")" "$tools/$tool"
done
bare() { env -i LC_ALL=C PATH="$tools" "$@"; }
bare bash -c 'for x in python python3 git; do if command -v "$x"; then exit 1; fi; done'
isolated() (cd "$src" && bare bash build_b4.sh "$@")
clean() {
    local stage
    for stage in "$base"/.nova-b4.*; do [[ ! -e $stage && ! -L $stage ]]; done
}
build() {
    "$@" "$dst" >"$out" 2>"$err" || { cat "$err" >&2; exit 1; }
    [[ ! -s $out && ! -s $err && -d $dst && ! -L $dst ]]
    clean
}
# Include dotfiles and the manifest in the count. Recreate the exact manifest.
snapshot() (
    cd "$1"
    shopt -s dotglob nullglob
    local items=(*) names=(emit check prefix.h c11.sh)
    if [[ $2 == series ]]; then names+=(check-series); fi
    (( ${#items[@]} == ${#names[@]} + 1 ))
    for f in "${names[@]}" SHA256SUMS; do
        [[ -f $f && ! -L $f ]]
        case $f in
            emit|check|check-series) [[ -x $f ]] ;;
            *) [[ ! -x $f ]] ;;
        esac
        stat -c '%a %n' -- "$f"
    done
    sha256sum "${names[@]}" > "$tmp/manifest"
    cmp -s SHA256SUMS "$tmp/manifest"
    sha256sum "${names[@]}" SHA256SUMS
)
digest() { sha256sum < "$1" | cut -d' ' -f1; }
printf '%s' 'fn f()->bool{return false && f()}' > "$tmp/cycle"
printf '%s\n' '{"code":"B4_CYCLE","reason":"recursive_call","pos":"1:4","span":[3,4]}' > "$tmp/json"
printf '0\n0\n' > "$tmp/two"
for profile in owner counter; do
    modules="$base/$profile"
    mkdir "$modules"
    source "./${profile}_sources.sh"
    "${profile}_sources" "$modules"
    source ./split_sources.sh
    split_sources "$modules"
    for cc in gcc clang; do
        key=$profile-$cc
        kit="$kits/$key"
        moved="$base/issued $key"
        snapshot "$kit" series > /dev/null
        opts=(--split-steps --profile "$profile" --cc "$cc")
        build isolated "${opts[@]}" --seed "$kit/emit" --with-series
        snapshot "$dst" series > "$tmp/before"
        mv "$dst" "$moved"
        snapshot "$moved" series > "$tmp/after"
        cmp -s "$tmp/before" "$tmp/after"
        for f in check check-series prefix.h c11.sh; do cmp -s "$kit/$f" "$moved/$f"; done
        if cmp -s "$kit/emit" "$moved/emit"; then exit 1; fi
        nm "$moved/emit" > "$tmp/nm"
        for phase in begin finish accept; do grep -q " T fn_profile_$phase\$" "$tmp/nm"; done
        for input in "$modules/check.nova" "$modules/generator.nova"; do
            bare "$kit/emit" --diagnostics=json < "$input" > "$tmp/body" 2>"$err"
            [[ -s $tmp/body && ! -s $err ]]
            cat "$kit/prefix.h" "$tmp/body" > "$tmp/expected"
            bare bash "$moved/c11.sh" --diagnostics=json < "$input" >"$out" 2>"$err"
            cmp -s "$tmp/expected" "$out"
            [[ ! -s $err ]]
        done
        bare "$moved/check" < "$modules/generator.nova" >"$out" 2>"$err"
        [[ ! -s $out && ! -s $err ]]
        bare "$moved/check-series" "$modules/check.nova" "$modules/generator.nova" >"$out" 2>"$err"
        cmp -s "$tmp/two" "$out"
        [[ ! -s $err ]]
        rc=0
        bare bash "$moved/c11.sh" --diagnostics=json --capacity=0 \
            < "$tmp/cycle" >"$out" 2>"$err" || rc=$?
        [[ $rc == 2 && ! -s $out ]]
        cmp -s "$tmp/json" "$err"
        if [[ $key == owner-gcc || $key == counter-clang ]]; then
            build bash build_b4.sh --with-series "${opts[@]}"
            snapshot "$dst" series > "$tmp/again"
            route=python-series
        else
            build isolated --seed "$moved/emit" "${opts[@]}"
            snapshot "$dst" single > "$tmp/again"
            # Drop only the optional file and recompute the expected manifest.
            cp -pR "$moved" "$base/reduced"
            (cd "$base/reduced" && rm check-series && sha256sum emit check prefix.h c11.sh > SHA256SUMS)
            snapshot "$base/reduced" single > "$tmp/before"
            rm -r -- "$base/reduced"
            route=self-single
        fi
        cmp -s "$tmp/before" "$tmp/again"
        rm -r -- "$dst"
        echo "match $key $(digest "$moved/emit") $(digest "$moved/SHA256SUMS") $route"
    done
done

refuse() {
    local label=$1 expected=$2 rc=0
    shift 2
    isolated "$@" "$dst" >"$out" 2>"$err" || rc=$?
    [[ $rc == "$expected" && ! -s $out ]]
    clean
    case $label in
        occupied) [[ -f $dst && ! -L $dst && $(cat "$dst") == keep ]]; rm "$dst" ;;
        dangling) [[ -L $dst && $(readlink "$dst") == missing ]]; rm "$dst" ;;
        *) [[ ! -e $dst && ! -L $dst ]] ;;
    esac
    echo "refused $label $rc"
}
ordinary=(--profile owner --with-series --seed "$kits/owner-gcc/emit")
split=(--split-steps "${ordinary[@]}")
refuse implicit 2 --split-steps
refuse base 2 --profile base --split-steps
refuse discard 2 --split-steps --profile discard
refuse unified 2 --unified "${ordinary[@]}"
refuse repeated 2 "${split[@]}" --split-steps
refuse value 2 --split-steps=1 "${ordinary[@]}"
refuse repeated-series 2 "${split[@]}" --with-series
refuse empty 1 --split-steps --profile owner --seed /bin/true
refuse failed 1 --split-steps --profile counter --seed /bin/false
printf keep > "$dst"
refuse occupied 2 "${split[@]}"
ln -s missing "$dst"
refuse dangling 2 "${split[@]}"

# Drift must be caught before a seed can run, even for harmless whitespace.
printf '%s\n' '#!/usr/bin/env bash' 'echo called > "${0%/*}/called"' 'exit 97' > "$base/probe"
chmod +x "$base/probe"
for part in native_check.nova emit_driver.c split_body.c; do
    sed -e 's/^    let plan = CallBudget /     let plan = CallBudget /' \
        -e 's/^static int compile(/static  int compile(/' "$part" > "$src/$part"
    if cmp -s "$part" "$src/$part"; then exit 1; fi
    refuse "$part" 2 --profile owner --split-steps --seed "$base/probe"
    [[ ! -e $base/called ]]
    if [[ $part == split_body.c ]]; then
        build isolated "${ordinary[@]}"
        snapshot "$dst" series > /dev/null
        cmp -s "$dst/SHA256SUMS" "$kits/owner-gcc/SHA256SUMS"
        rm -r -- "$dst"
        echo 'ordinary owner-gcc unchanged'
    fi
    cp "$part" "$src/"
done

mv "$tools/gcc" "$tools/actual-gcc"
cat > "$tools/gcc" <<'STUB'
#!/usr/bin/env bash
for arg in "$@"; do
    if [[ $arg == series_check.c ]]; then echo late >&2; exit 23; fi
done
exec actual-gcc "$@"
STUB
chmod +x "$tools/gcc"
refuse late 23 "${split[@]}"
grep -qx 'late' "$err"
echo verified
