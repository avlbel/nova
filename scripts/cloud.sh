#!/usr/bin/env bash
# Из корня Nova: bash scripts/cloud.sh [check|install|test|extras]
set -euo pipefail
cd "$(dirname "$0")/../compiler"
export PYTHONDONTWRITEBYTECODE=1
mode=${1:-check}
case "$mode" in
  install|check|test|extras) ;;
  *) echo 'Ожидается check, install, test или extras' >&2; exit 2 ;;
esac
has_llvm() { python3 -c 'from llvm_native import load_library; print(load_library()._name)'; }
apt_run() {
  if (( EUID == 0 )); then apt-get "$@"
  elif command -v sudo >/dev/null; then sudo -n apt-get "$@"
  else echo 'Нужны root или sudo без пароля для установки пакетов.' >&2; return 1
  fi
}
if [[ $mode == install || $mode == extras ]]; then
  packages=()
  for tool in python3 git gcc g++; do
    command -v "$tool" >/dev/null || packages+=("$tool")
  done
  if ! command -v cc >/dev/null || [[ ! -f /usr/include/stdio.h ]]; then
    packages+=(build-essential)
  fi
  if ! command -v objdump >/dev/null || ! command -v nm >/dev/null || ! command -v size >/dev/null; then
    packages+=(binutils)
  fi
  command -v taskset >/dev/null || packages+=(util-linux)
  if [[ $mode == extras ]]; then
    for tool in clang rustc; do
      command -v "$tool" >/dev/null || packages+=("$tool")
    done
  fi
  need_llvm=no
  has_llvm >/dev/null 2>&1 || need_llvm=yes
  if (( ${#packages[@]} )) || [[ $need_llvm == yes ]]; then
    command -v apt-get >/dev/null || { echo 'Для установки требуется Debian/Ubuntu с APT.' >&2; exit 1; }
    apt_run update
    if [[ $need_llvm == yes ]]; then
      lib=
      for candidate in libllvm19 libllvm17t64 libllvm17; do
        if LC_ALL=C apt-cache policy "$candidate" | grep -E 'Candidate: [0-9]' >/dev/null; then
          lib=$candidate; break
        fi
      done
      [[ -n $lib ]] || { echo 'Нужна LLVM 19 или 17. Проверь NOVA_LLVM_LIB и источники APT.' >&2; exit 1; }
      packages+=("$lib")
    fi
    apt_run install -y --no-install-recommends "${packages[@]}"
  fi
fi

git rev-parse HEAD
git status -sb
uname -sm
python3 - <<'PY'
import os, platform, sys
print("Python", sys.version.split()[0], platform.platform())
if sys.version_info < (3, 10):
    sys.exit("Требуется Python 3.10+")
print("CPU affinity:", sorted(os.sched_getaffinity(0)))
PY
grep -m1 'model name' /proc/cpuinfo || true
for f in /sys/fs/cgroup/{cpu.max,memory.max}; do
  if [[ -r $f ]]; then echo "$f: $(cat "$f")"; fi
done
for tool in cc gcc g++ objdump nm size taskset; do "$tool" --version | sed -n '1p'; done
for tool in clang rustc; do
  if command -v "$tool" >/dev/null; then "$tool" --version | sed -n '1p'
  else echo "$tool отсутствует (дополнительный инструмент)"; fi
done
python3 - <<'PYTHON'
from importlib.metadata import PackageNotFoundError, version
try:
    print("tiktoken", version("tiktoken"))
except PackageNotFoundError:
    print("tiktoken отсутствует (подсчёт токенов)")
PYTHON
if command -v goose >/dev/null; then
  echo "goose: $(command -v goose) — проверь совместимость вручную"
else echo 'Goose отсутствует (дополнительное сравнение)'; fi
has_llvm
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
printf '#include <iostream>\nint main(){return 0;}\n' | g++ -std=c++17 -x c++ - -o "$tmp/cpp"
"$tmp/cpp"
python3 nova01.py --check examples/v01/compact.nova
python3 nova01.py examples/v01/compact.nova -o "$tmp/compact"
"$tmp/compact"
python3 nova01.py --backend llvm --object examples/v01/compact.nova -o "$tmp/compact.o"
cc "$tmp/compact.o" -o "$tmp/compact-llvm"
"$tmp/compact-llvm"
python3 versus_c/stream/measure.py
if [[ $mode == test ]]; then
  python3 -m unittest discover -v
fi
