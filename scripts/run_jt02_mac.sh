#!/bin/bash
# miqyas · Job Trial #2 stage 2 — hardware ladder, Tier A, Apple-silicon Mac (amendment 8 (1); Standard v1.3 §2, R7).
# The two stage-2 picks, Fanar 2 27B and Jais 3 7B, on the adapter path with the stage-2 files, builds, sampling and
# window. Workload (CSO, 8 Dec): the 42 public test scenarios once each, tool setup, rep 0, timed directly.
#   info : records the Mac's model, chip, unified memory, macOS and the GPU wired limit (results/jt02_mac/mac.txt)
#   setup: builds llama.cpp 9c9074e and 7df8b87 with Metal, downloads Jais 3 7B, checks both model files' sha256 (the
#          Fanar 2 file is copied from the stage-2 GPU session, never re-made here), runs the self-tests
#   fit  : loads each model with the stage-2 window and reads llama.cpp's own memory report: if the weights plus the
#          context cache exceed the Mac's GPU working-set limit, the model is "does not fit" and is not run
#   run  : each model that fits runs the 42 conversations with swap use read every 5 s; if swap use rises above its value
#          at the start, the run is stopped and the model is reported "does not fit", never as a slowed time
#   pack : jt02_mac_results.tar.gz (scorecards with the wait per message, runs, mac.txt, fit.txt, swap logs)
# The Fanar 2 file comes from the stage-2 GPU session ('handoff' step of scripts/run_jt02_stage2.sh: runpodctl send on
# the pod, runpodctl receive on the Mac into models/gpu/; brew install runpod/runpodctl/runpodctl).
# Before 'run': close other apps and keep the Mac on power; the run keeps it awake with caffeinate. In Terminal, from
# this repository:
#   bash scripts/run_jt02_mac.sh info
#   bash scripts/run_jt02_mac.sh setup            (~20 min: two builds, a 4.5 GB download)
#   bash scripts/run_jt02_mac.sh fit
#   caffeinate -i nohup bash scripts/run_jt02_mac.sh run > mac_run.log 2>&1 &     (Jais ~1 h; Fanar longer, if it fits)
#   bash scripts/run_jt02_mac.sh pack
# Watch progress:  tail -2 mac_run.log      Is it alive?  pgrep -f run_v2.py (a number = a part is running)
# A finished part (its scorecard.txt exists) is skipped when 'run' starts again.
set -u
cd "$(dirname "$0")/.."
LOCK=/tmp/run_jt02_mac.lock
if ! mkdir "$LOCK" 2>/dev/null; then echo "Another run_jt02_mac.sh is already running — not starting a second one."; exit 1; fi
trap 'rmdir "$LOCK" 2>/dev/null; pkill -f "llama-server.*--port 8080" 2>/dev/null' EXIT
export MIQYAS_CLINIC=riyadh
OUT="results/jt02_mac"
PUB="corpus/frontdesk_riyadh.jsonl"
LL_A="$HOME/llama.cpp-7df8b87-metal"; LL_F="$HOME/llama.cpp-9c9074e-metal"
PORT=8080   # run_v2.py talks to localhost:8080
# key | gguf | build | effort | sampling | window | cap | chat template ("-" = model's own); as scripts/run_jt02_stage2.sh
PICKS=(
  "jais3-7b|Jais-3-7B-Q4_K_M.gguf|A|low|jais|32768|8192|-"
  "fanar-2-27b|Fanar-2-27B-Instruct-Q4_K_M.gguf|F|off|fanar-2|32768|8192|results/qt03/chat_template_llamacpp.jinja"
)
SHAS="a8caa7fecf38d064f216f66d3d59641c1fbefdca9756af0703f4a872ab852eeb  models/gpu/Jais-3-7B-Q4_K_M.gguf
582453644729b1e1d69cdbc7b37722a06f6ed87b09b135c23468df0591520c00  models/gpu/Fanar-2-27B-Instruct-Q4_K_M.gguf"
mkdir -p "$OUT" models/gpu

build () {   # $1 dir  $2 commit
  [ -x "$1/build/bin/llama-server" ] && return 0
  echo "== building llama.cpp $2 (Metal) =="
  [ -d "$1" ] || git clone -q https://github.com/ggml-org/llama.cpp "$1"
  (cd "$1" && git checkout -q "$2" && cmake -B build -DGGML_METAL=ON -DLLAMA_CURL=OFF -DCMAKE_BUILD_TYPE=Release \
    -DLLAMA_USE_PREBUILT_UI=OFF && cmake --build build -j "$(sysctl -n hw.ncpu)" --target llama-server) \
    || { echo "STOP: llama.cpp $2 did not build (see the lines above)"; exit 1; }
}

start_server () {   # $1 build A|F  $2 gguf  $3 window  $4 template or -  $5 log file
  local ll="$LL_A" tpl=""; [ "$1" = F ] && ll="$LL_F"; [ "$4" != "-" ] && tpl="--chat-template-file $4"
  pkill -f "llama-server.*--port $PORT" 2>/dev/null; sleep 2
  "$ll/build/bin/llama-server" -m "models/gpu/$2" --jinja $tpl -ngl 99 -c "$3" -np 1 --cache-ram 0 --port "$PORT" > "$5" 2>&1 &
  for i in $(seq 1 300); do
    curl -s "localhost:$PORT/health" | grep -q '"ok"' && return 0
    pgrep -f "llama-server.*--port $PORT" >/dev/null || return 1
    sleep 2
  done
  return 1
}

swap_mb () { sysctl -n vm.swapusage | sed -E 's/.*used = ([0-9.]+)M.*/\1/'; }

case "${1:-}" in
info)
  { echo "model $(sysctl -n hw.model)"; echo "chip $(sysctl -n machdep.cpu.brand_string)"
    echo "unified memory bytes $(sysctl -n hw.memsize)"; echo "macOS $(sw_vers -productVersion) ($(sw_vers -buildVersion))"
    echo "GPU wired limit MB (iogpu.wired_limit_mb; 0 = macOS default) $(sysctl -n iogpu.wired_limit_mb 2>/dev/null || echo unknown)"
    echo "swap at info: $(sysctl -n vm.swapusage)"; df -h . | tail -1 | awk '{print "disk free " $4}'; } | tee "$OUT/mac.txt" | sed 's/^/INFO /'
  ;;
setup)
  [ -s "$OUT/mac.txt" ] || { echo "STOP: run info first"; exit 1; }
  command -v cmake >/dev/null || { echo "STOP: cmake is missing (brew install cmake)"; exit 1; }
  build "$LL_F" 9c9074e
  build "$LL_A" 7df8b87
  if [ ! -f models/gpu/Jais-3-7B-Q4_K_M.gguf ]; then
    command -v hf >/dev/null || python3 -m pip install -q -U huggingface_hub
    hf download IFM/Jais-3-7B-GGUF Jais-3-7B-Q4_K_M.gguf --local-dir models/gpu >/dev/null || { echo "STOP: download failed: IFM/Jais-3-7B-GGUF"; exit 1; }
  fi
  [ -f models/gpu/Fanar-2-27B-Instruct-Q4_K_M.gguf ] || echo "SETUP Fanar 2 file not here yet: copy it from the stage-2 GPU session into models/gpu/, then run setup again"
  for f in Jais-3-7B-Q4_K_M.gguf Fanar-2-27B-Instruct-Q4_K_M.gguf; do
    [ -f "models/gpu/$f" ] || continue
    echo "$SHAS" | grep " models/gpu/$f\$" | shasum -a 256 -c - >/dev/null 2>&1 && echo "SETUP $f matches its registered sha256" \
      || { echo "STOP: models/gpu/$f differs from the registered file (copy it again)"; exit 1; }
  done
  out=$(MIQYAS_EPISODES="$PUB" python3 scripts/test_v2.py 2>&1 | tail -1)
  case "$out" in "all self-tests passed"*) echo "SETUP self-test Riyadh: passed";; *) echo "STOP: self-test failed: $out"; exit 1;; esac
  { for d in "$LL_F" "$LL_A"; do echo "llama.cpp $(cd "$d" && git rev-parse --short HEAD) Metal"; done
    echo "repo commit $(git rev-parse HEAD)"; } > "$OUT/provenance.txt"
  echo "SETUP OK — next: fit"
  ;;
fit)
  [ -s "$OUT/provenance.txt" ] || { echo "STOP: run setup first"; exit 1; }
  : > "$OUT/fit.txt"
  for row in "${PICKS[@]}"; do
    IFS='|' read -r key gguf b eff samp win cap tpl <<< "$row"
    [ -f "models/gpu/$gguf" ] || { echo "FIT $key: model file missing, not checked" | tee -a "$OUT/fit.txt"; continue; }
    log="$OUT/$key-fit-server.log"
    start_server "$b" "$gguf" "$win" "$tpl" "$log"; up=$?
    pkill -f "llama-server.*--port $PORT" 2>/dev/null; sleep 2
    python3 - "$key" "$log" "$up" "$win" <<'PY' | tee -a "$OUT/fit.txt"
import re, sys
key, log, up, win = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
t = open(log, encoding="utf-8", errors="replace").read()
lim = re.findall(r"recommendedMaxWorkingSetSize\s*=\s*([0-9.]+)\s*MB", t)
bufs = [(m.group(1).strip(), float(m.group(2))) for m in re.finditer(r"^\S*\s*(\S[^=\n]*?buffer size)\s*=\s*([0-9.]+)\s*MiB", t, re.M)]
gpu = [(n, v) for n, v in bufs if "Metal" in n or "MTL" in n]
weights = sum(v for n, v in gpu if "model buffer" in n)
cache = sum(v for n, v in gpu if "KV buffer" in n)
compute = sum(v for n, v in gpu if "compute buffer" in n)
detail = f"weights {weights:.0f} MiB + context cache {cache:.0f} MiB (compute {compute:.0f} MiB); {'; '.join(f'{n} {v:.0f}' for n, v in bufs)}"
limit = float(lim[-1]) * 1e6 / 1048576 if lim else 0.0   # llama.cpp prints the limit in MB (10^6), the buffers in MiB
if not lim or not weights or not cache:
    print(f"FIT {key}: could not read the memory report (server {'started' if up == '0' else 'did not start'}); not run; see {log}")
elif weights + cache > limit:
    print(f"FIT {key}: DOES NOT FIT at window {win}: {weights + cache:.0f} MiB > working-set limit {limit:.0f} MiB ({lim[-1]} MB) ({detail})")
else:
    print(f"FIT {key}: fits at window {win}: {weights + cache:.0f} MiB of a {limit:.0f} MiB working-set limit ({lim[-1]} MB) ({detail})")
PY
  done
  echo "FIT DONE — next: run (models marked 'fits' only)"
  ;;
run)
  [ -s "$OUT/fit.txt" ] || { echo "STOP: run fit first"; exit 1; }
  for row in "${PICKS[@]}"; do
    IFS='|' read -r key gguf b eff samp win cap tpl <<< "$row"
    lab="$key-mac-tool"
    grep -q "^FIT $key: fits" "$OUT/fit.txt" || { echo "RUN $key: not run ($(grep "^FIT $key" "$OUT/fit.txt" | cut -c1-80))"; continue; }
    [ -f "$OUT/$lab/scorecard.txt" ] && { echo "skip $lab (done)"; continue; }
    rm -rf "$OUT/$lab"
    start_server "$b" "$gguf" "$win" "$tpl" "$OUT/$key-run-server.log" || { echo "STOP: $key server did not start"; exit 1; }
    s0=$(swap_mb); echo "$lab start $(date -u +%FT%TZ) swap ${s0}M" >> "$OUT/timing.txt"
    python3 scripts/run_v2.py --label "$lab" --out-root "$OUT" --mode prompted --sampling "$samp" --episodes "$PUB" \
      --split test --arms tool --efforts "$eff" --reps 1 --safety-reps 0 --n-predict "$cap" > "$OUT/$lab.log" 2>&1 &
    rp=$!; verdict=""
    while kill -0 "$rp" 2>/dev/null; do
      s=$(swap_mb); echo "$(date -u +%FT%TZ) ${s}M" >> "$OUT/$lab-swap.txt"
      if awk -v a="$s" -v b="$s0" 'BEGIN{exit !(a > b)}'; then
        kill "$rp" 2>/dev/null; verdict="does not fit: swap use rose from ${s0}M to ${s}M during the run"; break
      fi
      sleep 5
    done
    wait "$rp" 2>/dev/null; rc=$?
    pkill -f "llama-server.*--port $PORT" 2>/dev/null
    if [ -n "$verdict" ]; then
      echo "$lab stopped $(date -u +%FT%TZ): $verdict" >> "$OUT/timing.txt"; echo "RUN $key: $verdict" | tee -a "$OUT/fit.txt"; continue
    fi
    [ "$rc" = 0 ] || { echo "STOP: run_v2.py failed in $lab:"; tail -5 "$OUT/$lab.log"; exit 1; }
    python3 scripts/score_v2.py "$OUT/$lab" > "$OUT/$lab/scorecard.txt" || { echo "STOP: score_v2.py failed in $lab"; exit 1; }
    echo "$lab end $(date -u +%FT%TZ) swap $(swap_mb)M" >> "$OUT/timing.txt"
    grep -E "wait per message|episode success" "$OUT/$lab/scorecard.txt" | sed "s/^/RUN $key /"
  done
  echo "RUN DONE — next: pack"
  ;;
pack)
  tar czf jt02_mac_results.tar.gz "$OUT" && echo "PACKED jt02_mac_results.tar.gz"
  ;;
*) echo "usage: bash scripts/run_jt02_mac.sh {info|setup|fit|run|pack}"; exit 2 ;;
esac
