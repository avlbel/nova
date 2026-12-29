#!/usr/bin/env bash
# Usage: bash replay.sh /path/to/checkout /fresh/path
set -euo pipefail
if (( $# != 2 )); then echo 'expected checkout and fresh directory' >&2; exit 2; fi
repo=$(realpath -e "$1")
here=$(dirname -- "$(realpath -e "$0")")
rev=17b3a03058800748ff483a2b016cc755df20c1d5
mkdir -- "$2"
trial=$(realpath -e "$2")
mkdir "$trial/candidate" "$trial/ref" "$trial/tools"
parts=(compiler/runtime01.h 'compiler/bootstrap/*.nova' 'compiler/bootstrap/*_sources.sh'
       compiler/bootstrap/pack_owner.sh 'compiler/bootstrap/*.h'
       compiler/bootstrap/{split_body.c,native_check_driver.c,emit_driver.c})
git -C "$repo" archive "$rev" -- "${parts[@]}" | tar -xf - -C "$trial/candidate"
candidate="$trial/candidate/compiler/bootstrap"
cp "$here/owner_sources.sh" "$candidate/owner_sources.sh"
# Read the exact tool list from the archived text, without importing Python.
tools=$(git -C "$repo" show "$rev:compiler/bootstrap/series_install.py" |
        awk -F '"' '/^TOOLS = "/ { print $2; found++ } END { if (found != 1) exit 2 }')
for name in $tools; do
    binary=$(type -P "$name")
    ln -s "$binary" "$trial/tools/$name"
done
isolated=(env -i LC_ALL=C PATH="$trial/tools" bash)
"${isolated[@]}" "$here/matrix.sh" "$candidate" "$trial/matrix" > "$trial/matrix.txt"
"${isolated[@]}" "$here/reject.sh" "$candidate" "$trial/negative" > "$trial/negative.txt"
# Independent, archived reference. The candidate input tree has already run.
git -C "$repo" archive "$rev" -- "${parts[@]}" compiler/bootstrap/dual_stage.py \
    compiler/bootstrap/dual-site/{shrink,plain}.json | tar -xf - -C "$trial/ref"
prior="$trial/ref/compiler/bootstrap"
python3 -BS "$prior/dual_stage.py" "$trial/staged" > "$trial/origin.txt"
python3 -BS "$here/expected.py" "$prior/dual-site" > "$trial/expected.txt"
cmp "$trial/matrix.txt" "$trial/expected.txt"
"${isolated[@]}" "$here/compare.sh" "$trial/staged/bootstrap" "$candidate" "$trial/compare" > "$trial/match.txt"
cat "$trial/match.txt" "$trial/negative.txt"
echo '32 source fingerprints match'
