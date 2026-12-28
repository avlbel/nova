#!/usr/bin/env bash
# Private experiment only. KIT must be an existing trusted B4 compiler.
set -euo pipefail
source "$(dirname "$0")/build_variant.sh" reset_count "$@"
