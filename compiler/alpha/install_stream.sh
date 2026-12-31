#!/usr/bin/env bash
# Post-bootstrap installation. The parent directory and owner kit must be trusted.
set -euo pipefail

usage() {
    echo 'usage: bash install_stream.sh --cc gcc|clang [--with-advice] OWNER NEW_DIRECTORY' >&2
    exit 2
}
[[ $# -ge 2 && $1 == --cc && ( $2 == gcc || $2 == clang ) ]] || usage
cc=$2
shift 2
advice=0
if [[ ${1:-} == --with-advice ]]; then
    advice=1
    shift
fi
[[ $# == 2 && -n $1 && -n $2 ]] || usage
owner=$(realpath -e -- "$1")
parent=$(realpath -e -- "$(dirname -- "$2")")
dest="$parent/$(basename -- "$2")"
[[ -d $parent && ! -e $dest && ! -L $dest ]] || usage
cd "$(dirname -- "$0")"
work=$(mktemp -d -- "$parent/.nova-install.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
kit="$work/kit"
mkdir -p "$kit/bin" "$kit/lib" "$kit/examples"
if (( advice )); then
    bash advice/build.sh --cc "$cc" "$owner" "$work/pair"
    mv "$work/pair/check" "$work/pair/suggest" "$kit/lib/"
    cp advice/nova-suggest.sh "$kit/bin/nova-suggest"
    chmod +x "$kit/bin/nova-suggest"
    cp advice/loan.nova "$kit/examples/reborrow-error.nova"
    cp advice/SUGGEST.md "$kit/"
else
    bash build_profile.sh --cc "$cc" "$owner" "$kit/lib/check"
fi
cp "$owner/emit" "$owner/prefix.h" ../stream01.h "$kit/lib/"
cp wc.nova crlf.nova "$kit/examples/"
cp nova-stream.sh "$kit/bin/nova-stream"
chmod +x "$kit/bin/nova-stream"
cp STREAM_KIT.md "$kit/README.md"
(
    cd "$kit/lib"
    sha256sum check emit prefix.h stream01.h > SHA256SUMS
    if (( advice )); then sha256sum suggest SHA256SUMS > SUGGEST.sha256; fi
)
(
    cd "$kit"
    sha256sum bin/nova-stream lib/SHA256SUMS examples/wc.nova examples/crlf.nova README.md > SHA256SUMS
    if (( advice )); then
        sha256sum bin/nova-suggest lib/SUGGEST.sha256 examples/reborrow-error.nova SUGGEST.md >> SHA256SUMS
        bin/nova-suggest examples/wc.nova
        status=0
        bin/nova-suggest examples/reborrow-error.nova > "$work/out" 2> "$work/error" || status=$?
        [[ $status == 2 && ! -s $work/out ]]
        grep -qF '"suggest":{"insert":"&mut ","at":[296],"checked":true}' "$work/error"
    fi
)
"$kit/bin/nova-stream" -o "$work/count" "$kit/examples/wc.nova"
"$kit/bin/nova-stream" -o "$work/filter" "$kit/examples/crlf.nova"
printf 'a b\r\nc' | "$work/filter" | "$work/count" > "$work/result"
printf '1 3 5\n' | cmp - "$work/result" >&2
# GNU mv -n may return success on a collision. Check that the move took place.
mv -Tn -- "$kit" "$dest"
[[ ! -e $kit ]]
