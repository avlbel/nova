#!/usr/bin/env bash
# TASK = S U N W R as numbers 1 through 5. The third argument is for controls.
set -euo pipefail
[[ ( $# == 2 || $# == 3 ) && $1 =~ ^[1-5]$ && -d $2 ]] || exit 2
block=${3:-4096}
[[ $block == 1 || $block == 17 || $block == 4096 ]] || exit 2
src=$(dirname -- "$(realpath -e -- "$0")")
out=$(realpath -e -- "$2")
[[ ! -e $out/program && ! -L $out/program ]] || exit 2
work=$(mktemp -d -- "$out/.stream-go.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cp "$src/stream.go" "$work/"
printf 'package main\nconst task = %d\nconst block = %d\n' "$1" "$block" > "$work/task.go"
(
    cd "$work"
    export CGO_ENABLED=0 GOENV=off GO111MODULE=off GOWORK=off GOTOOLCHAIN=local
    export GOPROXY=off GOSUMDB=off GOFLAGS= TMPDIR="$work"
    go build -trimpath -buildvcs=false -ldflags=-buildid= -o program stream.go task.go
)
ln -T -- "$work/program" "$out/program"
