#!/usr/bin/env bash
# qt-07 (Waraqa v1 FP16 against v1-int8): the runs on one machine, through scripts/qt07_run.py.
# MACHINE is apple (the rented Mac mini M4) or older_x86 (the RunPod pod on a 2017-era EPYC). Run from the root of a
# job-trials checkout at the registered commit. Steps, in order:
#
#   bash scripts/run_qt07.sh cpu                      older_x86 only, first: is this pod's CPU a 2017-era EPYC? (MATCH or
#                                                     NO MATCH; on NO MATCH stop the pod and try another)
#   bash scripts/run_qt07.sh setup MACHINE            Python 3.13.18 and the package lock (through uv), the model files at
#                                                     the pinned revision, the machine record, the pins check
#   bash scripts/run_qt07.sh inputs qt07_run_inputs.tar   unpacks the 31 page images, checks every sha256
#   bash scripts/run_qt07.sh check MACHINE            the harness check on b06_p115s, a page outside the set (share the
#                                                     CHECK lines; any STOP line stops here)
#   apple:     caffeinate -i nohup bash scripts/run_qt07.sh run apple > qt07_run_apple.log 2>&1 &
#   older_x86: setsid nohup bash scripts/run_qt07.sh run older_x86 > qt07_run_older_x86.log 2>&1 < /dev/null &
#              (progress: tail -3 on the log; RUN DONE at the end; a STOP line ends it; alive while
#              ps aux | grep -c "[q]t07_run.py" prints 1 or more, so a still log line alone is not a stop)
#   bash scripts/run_qt07.sh pack MACHINE             writes qt07_MACHINE_results.tar.gz and prints its sha256 (run
#                                                     also rewrites it after each part; a re-run skips finished parts)
#
# Results go to results/qt07/MACHINE. Nothing is sent anywhere and nothing is spent; setup is the only step that uses
# the network (uv, Python, PyPI, Hugging Face). On older_x86 every step runs on CPUs 0-3 only (taskset): the trial's
# 4-thread limit. The pages' truth is not on the machine: scoring is done afterwards from the packed texts.
set -euo pipefail

PY_VERSION=3.13.18
UV_VERSION=0.14.0
REVISION=e4832897906b6de6fdbe4245653031ddc70ede33
HARNESS_PAGE=b06_p115s
HARNESS_JPG_SHA256=5c5625115216f59a73498e9337944bf874b923b96e4417d7e73596ec60a82eec
# The harness page's text from each checkpoint on the first machine that ran it (the Linux x86 workspace, 22 Dec);
# a different text here is reported, not a stop (cross_machine in the trial file).
REF_PAGE_V1=afec271a0a5cf20811423fc3de7b530f9756adb6e67514c5eaa43bd2ca704f7a
REF_PAGE_INT8=ad1ca2882c5f8128d8152b152691860ac49de5f74a70069e6b8624e8ad2d39c3

M=models/qt07
ENV=.qt07env
PYBIN="$ENV/bin/python"

step=${1:-}
machine=${2:-}

PAGES_CSV=trials/qt-07/pages.csv
CPUS=
need_machine() {
  case "$machine" in
    apple) ;;
    older_x86) CPUS=0-3 ;;
    test) CPUS=0-1; PAGES_CSV=${QT07_TEST_PAGES:?a CSV of spare pages} ;;   # the workspace test of this script; never reported
    *) echo "usage: bash scripts/run_qt07.sh $step apple|older_x86"; exit 2 ;;
  esac
  R=results/qt07/$machine
  mkdir -p "$R"
}

run_py() {
  if [ -n "$CPUS" ]; then taskset -c "$CPUS" "$PYBIN" "$@"; else "$PYBIN" "$@"; fi
}

sha_of() { "$PYBIN" -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$1"; }

pack_now() {
  local logs out
  logs=$(ls qt07_run_"$machine".log 2>/dev/null || true)
  out=qt07_${machine}_results.tar.gz
  tar -czf "$out" "$R" $logs
  echo "PACK $out $(sha_of "$out") $(wc -c < "$out" | tr -d ' ') bytes"
}

# One part of the run: skipped when its file shows it finished (a re-run after a lost connection or a crash), and
# the results archive is rewritten after it, so a lost machine costs at most the part in progress.
part() {
  local name=$1 done=$2
  shift 2
  if [ -f "$R/$done" ]; then echo "RUN $name finished before: skipped (to start over, move $R away)"; return 0; fi
  run_py "$@"
  pack_now
}

cpu_check() {
  local model flags ok=1
  model=$(lscpu | sed -n 's/^Model name:[[:space:]]*//p' | head -1)
  flags=" $(grep -m1 '^flags' /proc/cpuinfo | cut -d: -f2) "
  echo "CPU $model"
  echo "CPU logical CPUs here: $(nproc) (cgroup quota: $(cat /sys/fs/cgroup/cpu.max 2>/dev/null || echo none))"
  if echo "$model" | grep -Eq 'AMD EPYC 7[0-9]{2}1P?([^0-9]|$)'; then echo "CPU first-generation EPYC (2017): yes"; else echo "CPU first-generation EPYC (2017): no"; ok=0; fi
  case "$flags" in *" avx2 "*) echo "CPU avx2: yes" ;; *) echo "CPU avx2: no"; ok=0 ;; esac
  case "$flags" in *" avx512f "*) echo "CPU avx512: yes"; ok=0 ;; *) echo "CPU avx512: no" ;; esac
  case "$flags" in *vnni*) echo "CPU vnni: yes"; ok=0 ;; *) echo "CPU vnni: no" ;; esac
  if [ "$(nproc)" -lt 4 ]; then echo "CPU fewer than 4 logical CPUs"; ok=0; fi
  if [ "$ok" = 1 ]; then echo "CPU MATCH: an older x86 server processor as the trial defines it"; return 0; fi
  echo "CPU NO MATCH: stop this pod and try another"; return 2
}

case "$step" in
cpu)
  cpu_check
  ;;

setup)
  need_machine
  if [ "$machine" = apple ]; then
    [ "$(uname -s)-$(uname -m)" = Darwin-arm64 ] || { echo "STOP: not an Apple Silicon Mac"; exit 2; }
    major=$(sw_vers -productVersion | cut -d. -f1)
    [ "$major" -ge 15 ] || { echo "STOP: macOS $(sw_vers -productVersion); the wheels need 15 or later"; exit 2; }
  elif [ "$machine" = older_x86 ]; then
    cpu_check
  fi
  if [ -x .qt07tools/bin/uv ]; then UV=(.qt07tools/bin/uv)
  elif python3 -m venv .qt07tools >/dev/null 2>&1 && .qt07tools/bin/python -m pip install -q "uv==$UV_VERSION"; then UV=(.qt07tools/bin/uv)
  elif rm -rf .qt07tools && { python3 -m pip install -q --user "uv==$UV_VERSION" 2>/dev/null \
       || python3 -m pip install -q --user --break-system-packages "uv==$UV_VERSION"; }; then UV=(python3 -m uv)
  elif command -v uv >/dev/null; then UV=(uv)     # e.g. brew install uv, where python3 cannot make a venv
  else echo "STOP: no python3 with pip and no uv: install uv (brew install uv on a Mac) and run setup again"; exit 2
  fi
  export UV_PYTHON_INSTALL_DIR="$PWD/.qt07py" UV_CACHE_DIR="$PWD/.qt07cache"
  [ -x "$PYBIN" ] || "${UV[@]}" venv --python "$PY_VERSION" --python-preference only-managed "$ENV"
  "${UV[@]}" pip install --python "$PYBIN" -q -r scripts/qt07_requirements.txt
  got=$("$PYBIN" -c 'import platform; print(platform.python_version())')
  [ "$got" = "$PY_VERSION" ] || { echo "STOP: Python $got, not $PY_VERSION"; exit 2; }
  run_py scripts/qt07_run.py fetch --model-dir "$M" --revision "$REVISION"
  run_py scripts/qt07_run.py machine --out "$R"
  git rev-parse HEAD > "$R/commit.txt"
  if [ -n "$CPUS" ]; then
    { echo "taskset -c $CPUS for every step"; echo "nproc under it: $(taskset -c "$CPUS" nproc)";
      echo "cgroup cpu.max: $(cat /sys/fs/cgroup/cpu.max 2>/dev/null || echo none)"; } > "$R/threads.txt"
    cat "$R/threads.txt"
  fi
  run_py scripts/qt07_run.py pins --model-dir "$M" --out "$R" --expect trials/qt-07/pins_expected.json
  echo "SETUP DONE $machine at job-trials $(cut -c1-7 "$R/commit.txt"): Python $got, waraqa $("$PYBIN" -c 'import importlib.metadata as m; print(m.version("waraqa"))')"
  ;;

inputs)
  tarball=${2:-}
  [ -f "$tarball" ] || { echo "usage: bash scripts/run_qt07.sh inputs qt07_run_inputs.tar"; exit 2; }
  tar -xf "$tarball"
  "$PYBIN" - "$HARNESS_PAGE" "$HARNESS_JPG_SHA256" <<'EOF'
import csv, hashlib, sys
from pathlib import Path
want = {r["page_id"]: r["jpg_sha256"] for r in csv.DictReader(open("trials/qt-07/pages.csv", encoding="utf-8", newline=""))}
want[sys.argv[1]] = sys.argv[2]
bad = [p for p, h in want.items() if not Path(f"qt07_images/{p}.jpg").is_file()
       or hashlib.sha256(Path(f"qt07_images/{p}.jpg").read_bytes()).hexdigest() != h]
if bad:
    sys.exit(f"STOP: missing or different images: {bad}")
print(f"INPUTS {len(want)} images in qt07_images/, every sha256 matches (30 pages + the harness page)")
EOF
  ;;

check)
  need_machine
  C=$R/check
  rm -rf "$C"
  run_py scripts/qt07_run.py page --model-dir "$M" --images qt07_images --pages-csv trials/qt-07/spares.csv \
    --pages "$HARNESS_PAGE" --out "$C" --workers 4 --repeats 2
  run_py scripts/qt07_run.py lines --model-dir "$M" --images qt07_images --pages-csv trials/qt-07/spares.csv \
    --pages "$HARNESS_PAGE" --out "$C" --repeats 1
  for v in v1 v1-int8; do
    t="$C/texts/page/$v/$HARNESS_PAGE.txt"
    [ -s "$t" ] || { echo "STOP: no page text for $v"; exit 2; }
    ref=$REF_PAGE_V1; [ "$v" = v1-int8 ] && ref=$REF_PAGE_INT8
    same=no; [ "$(sha_of "$t")" = "$ref" ] && same=yes
    echo "CHECK $v page text: $(wc -m < "$t" | tr -d ' ') characters; same as the first machine's: $same"
  done
  echo "CHECK DONE $machine: repeats identical, line crops identical across the two checkpoints"
  ;;

run)
  need_machine
  [ -f "$R/pins.json" ] || { echo "STOP: run setup first"; exit 2; }
  [ -f "$R/check/page_timing.json" ] || { echo "STOP: run check first"; exit 2; }
  echo "RUN START $machine $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  run_py scripts/qt07_run.py pins --model-dir "$M" --out "$R" --expect trials/qt-07/pins_expected.json
  allcores=(); [ "$machine" = apple ] && allcores=(--also-all-cores)
  part page page_timing.json scripts/qt07_run.py page --model-dir "$M" --images qt07_images \
    --pages-csv "$PAGES_CSV" --out "$R" --workers 4 --repeats 3 ${allcores[@]+"${allcores[@]}"}
  part lines lines.json scripts/qt07_run.py lines --model-dir "$M" --images qt07_images --pages-csv "$PAGES_CSV" \
    --out "$R" --repeats 3
  part cold cold_start.json scripts/qt07_run.py cold --model-dir "$M" --out "$R" --repeats 3
  echo "RUN DONE $machine $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  ;;

pack)
  need_machine
  [ -f "$R/cold_start.json" ] || echo "note: $R has no cold_start.json: the run did not finish"
  pack_now
  ;;

*)
  awk 'NR > 1 && /^set -e/ {exit} NR > 1' "$0"
  exit 2
  ;;
esac
