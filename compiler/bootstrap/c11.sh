#!/usr/bin/env bash
# Buffer the body so even the preamble stays private on a compiler refusal.
set -euo pipefail
args=()
if (( $# )) && [[ $1 == --diagnostics=json ]]; then
    args+=("$1")
    shift
fi
if (( $# )) && [[ $1 =~ ^--capacity=([0-9]+)$ ]]; then
    args+=("${BASH_REMATCH[1]}")
    shift
fi
if (( $# )); then
    echo 'usage: bash c11.sh [--diagnostics=json] [--capacity=N] < module.nova > library.c' >&2
    exit 2
fi
cd "$(dirname -- "$0")"
body=$(mktemp)
trap 'rm -f -- "$body"' EXIT
./emit "${args[@]}" > "$body"
cat prefix.h "$body"
