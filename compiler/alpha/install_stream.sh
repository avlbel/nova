#!/usr/bin/env bash
# Post-bootstrap installation. The parent directory and owner kit must be trusted.
set -euo pipefail

usage() {
    echo 'usage: bash install_stream.sh --cc gcc|clang OWNER NEW_DIRECTORY' >&2
    exit 2
}
[[ $# == 4 && $1 == --cc && ( $2 == gcc || $2 == clang ) && -n $3 && -n $4 ]] || usage
cc=$2
owner=$(realpath -e -- "$3")
parent=$(realpath -e -- "$(dirname -- "$4")")
dest="$parent/$(basename -- "$4")"
[[ -d $parent && ! -e $dest && ! -L $dest ]] || usage
cd "$(dirname -- "$0")"
work=$(mktemp -d -- "$parent/.nova-install.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
kit="$work/kit"
mkdir -p "$kit/bin" "$kit/lib" "$kit/examples"
bash build_profile.sh --cc "$cc" "$owner" "$kit/lib/check"
cp "$owner/emit" "$owner/prefix.h" ../stream01.h "$kit/lib/"
cp wc.nova crlf.nova "$kit/examples/"
cp nova-stream.sh "$kit/bin/nova-stream"
chmod +x "$kit/bin/nova-stream"
cp STREAM_KIT.md "$kit/README.md"
(
    cd "$kit/lib"
    sha256sum check emit prefix.h stream01.h > SHA256SUMS
)
(
    cd "$kit"
    sha256sum bin/nova-stream lib/SHA256SUMS examples/wc.nova examples/crlf.nova README.md > SHA256SUMS
)
"$kit/bin/nova-stream" -o "$work/count" "$kit/examples/wc.nova"
"$kit/bin/nova-stream" -o "$work/filter" "$kit/examples/crlf.nova"
printf 'a b\r\nc' | "$work/filter" | "$work/count" > "$work/result"
printf '1 3 5\n' | cmp - "$work/result" >&2
# GNU mv -n may return success on a collision. Check that the move took place.
mv -Tn -- "$kit" "$dest"
[[ ! -e $kit ]]
