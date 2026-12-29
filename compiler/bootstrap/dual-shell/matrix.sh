#!/usr/bin/env bash
# Collect unconditionally before consulting fingerprints. Never invoke a seed.
set -euo pipefail
if (( $# != 2 )); then echo 'expected candidate-cwd, fresh-output' >&2; exit 2; fi
if command -v python3 || command -v python || command -v git; then exit 2; fi
base=$(realpath -e "$1")
mkdir -- "$2"
root=$(realpath -e "$2")
work="$root/work"
mkdir "$work"
(
  cd "$base"
  source ./array_sources.sh
  source ./split_sources.sh
  source ./check_split_sources.sh
  for family in plain shrink; do
      for mode in owner counter; do
          source "./${mode}_sources.sh"
          for e in 0 1; do
              for c in 0 1; do
                  "${mode}_sources" "$work"
                  if [[ $family == shrink ]]; then array_sources "$work" "$mode"; fi
                  steps=''
                  if (( e )); then split_sources "$work"; steps=split; fi
                  if (( c )); then check_split_sources "$work" "$steps"; fi
                  for file in generator.nova check.nova; do
                      hash=$(sha256sum < "$work/$file")
                      printf '%s  %s-%s-e%sc%s-%s\n' "${hash%% *}" "$family" "$mode" "$e" "$c" "$file"
                  done
              done
          done
      done
  done
)
