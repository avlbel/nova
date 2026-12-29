#!/usr/bin/env bash
# Verify failures on absent or duplicate anchors. Keep all edits under the new directory.
set -euo pipefail
if (( $# != 2 )); then echo 'expected candidate-cwd, fresh-output' >&2; exit 2; fi
if command -v python3 || command -v python || command -v git; then exit 2; fi
base=$(realpath -e "$1")
mkdir -- "$2"
root=$(realpath -e "$2")
mkdir "$root/test" "$root/out"
cp "$base/../runtime01.h" "$root/"
cp "$base"/*.nova "$base"/*_sources.sh "$base"/*.h "$base/pack_owner.sh" "$root/test/"
cd "$root/test"
source ./owner_sources.sh
owner_sources "$root/out"
for tag in updates lhs position delimiter guard; do
    case "$tag" in
        updates) anchor='    let updates = mode >= 3'; file=locals.nova ;;
        lhs) anchor='                if lhs.kind != 1 { return lhs }'; file=locals.nova ;;
        position) anchor='                if row.kind == 15 { row.at = nodes[row.at].at }'; file=locals.nova ;;
        delimiter) anchor='// The prefix consists'; file=receiver_path.nova ;;
        guard) anchor='fn receiver_order('; file=receiver_path.nova ;;
    esac
    for keep in 0 2; do
        awk -v anchor="$anchor" -v keep="$keep" '
            index($0, anchor) == 1 { seen++; if (!keep) next; print }
            { print }
            END { if (seen != 1) exit 3 }
        ' "$base/$file" > "$file"
        # A fresh shell with errexit reproduces the builder call, including propagation
        # through counter_sources. Disable it in this parent only to check the status.
        for mode in owner counter; do
            set +e
            bash -euc 'source "./${1}_sources.sh"; "${1}_sources" "$2"' _ "$mode" "$root/out"
            rc=$?
            set -e
            if (( rc != 2 )); then echo "$mode $tag $keep returned $rc" >&2; exit 1; fi
        done
        printf '%s x%s rejected by owner and counter\n' "$tag" "$keep"
    done
    cp "$base/$file" "$file"
done
owner_sources "$root/out"
