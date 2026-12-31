#!/usr/bin/env bash
# Keep the original refusal and never open the source for writing.
set -euo pipefail

usage() {
    echo 'usage: nova-suggest SOURCE' >&2
    exit 2
}
[[ $# == 1 && -n $1 && ( $1 == - || $1 != -* ) ]] || usage
self=$(readlink -f -- "$0")
lib=${self%/*}/../lib
(
    cd "$lib"
    sha256sum check emit prefix.h stream01.h | cmp - SHA256SUMS >&2
    sha256sum suggest SHA256SUMS | cmp - SUGGEST.sha256 >&2
)
if [[ $1 == - ]]; then
    exec "$lib/suggest"
fi
exec "$lib/suggest" < "$1"
