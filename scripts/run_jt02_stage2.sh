#!/bin/bash
# miqyas · Job Trial #2 stage 2 — Riyadh clinic (trials/jt-02-riyadh-clinic.yaml, amendment 8): one GPU session for the
# two stage-2 picks, Fanar 2 27B and Jais 3 7B, both on the adapter path (run_v2.py --mode prompted), as in stage 1.
#   repro: the reproduction run. Items 1-10 of each pick's blind-audit packet (public set; the packets are paired, so the
#          same ten scenario/setup/rep triples for both): same files, builds, sampling and seeds as stage 1, on a fresh
#          server. Seeds are 1000 + 100 x rep + step, so a rep is re-run alone with --reps (rep + 1) and only the
#          registered rep is compared; the lower reps it also re-runs are reported as extra.
#   slice: the prayer-relative slice (amendment 8 item 4): six scenarios x three setups x 3 reps = 54 per pick, with the
#          week's Umm al-Qura prayer times added to the system prompt (--system-addendum). It runs only once the
#          slice file and the line match the sha256 registered by amendment 9 (below).
# Server: a fresh llama-server per pick and step, with the prompt cache in normal memory off (--cache-ram 0) for both:
# Fanar 2's stage-1 part ran that way (amendment 6), Jais 3 7B's ran on 16 Nov with the server default; amendment 6
# registered that the cache does not change what a model generates, and A55 keeps it off on every run. Fanar 2 uses its
# registered chat template. Builds with -DLLAMA_USE_PREBUILT_UI=OFF (amendment 7; the API is the same).
# The private flag review is not on this machine: it runs on the founder's machine the same day (addendum section 7).
# Pod: RTX 4090, PyTorch template, VOLUME DISK >= 150 GB (the Fanar 2 conversion peaks near 110 GB). Run every long step
# DETACHED:
#   setsid nohup bash scripts/run_jt02_stage2.sh setup > s2_setup.log 2>&1 < /dev/null &   (~1.3 h: 2 builds, Fanar conversion)
#        -> share the SETUP lines
#   setsid nohup bash scripts/run_jt02_stage2.sh repro > s2_repro.log 2>&1 < /dev/null &   (~30 min, 56 runs)
#   setsid nohup bash scripts/run_jt02_stage2.sh slice > s2_slice.log 2>&1 < /dev/null &   (~40 min, 108 runs)
#   bash scripts/run_jt02_stage2.sh handoff   (prints how to copy the checked Fanar 2 file to the Mac for the Tier A check)
#   bash scripts/run_jt02_stage2.sh pack
# Watch progress:  tail -2 s2_repro.log   or   ls results/jt02_stage2/
# Is it alive?  ps aux | grep -c "[r]un_v2.py"   (1 = a part is running);  ls -t results/jt02_stage2/*/runs.jsonl | head -1
# A finished part (its scorecard.txt exists) is never run again, so any step can be re-run after a lost connection;
# jt02_stage2_results.tar.gz is rewritten after every finished part. Part start and end times (UTC) go to timing.txt;
# the inference time for cost is the sum of the conversations' wall_s, so boot, builds and downloads never count (D4).
set -u
cd "$(dirname "$0")/.."
exec 9> /tmp/run_jt02_stage2.lock
if ! flock -n 9; then echo "Another run_jt02_stage2.sh is already running — not starting a second one."; exit 1; fi
export MIQYAS_CLINIC=riyadh
OUT="results/jt02_stage2"
PUB="corpus/frontdesk_riyadh.jsonl"
SLICE="corpus/frontdesk_riyadh_prayer.jsonl"
LINE="corpus/frontdesk_riyadh_prayer_line.txt"
SLICE_SHA="af432aba1a7218a3eabd7a53045fb69f356324a3a8f2be772fcf5b83155d8a46"   # registered by amendment 9 (the file, the
LINE_SHA="c75e56afe649f502eeda485d585c7c33ee25a21d14821b442725048601de2186"    # line, the reviewers' check)
LL_A="$HOME/llama.cpp-7df8b87"; LL_F="$HOME/llama.cpp-9c9074e"
# key | gguf | build | effort | sampling | window | cap | chat template ("-" = model's own)
PICKS=(
  "fanar-2-27b|Fanar-2-27B-Instruct-Q4_K_M.gguf|F|off|fanar-2|32768|8192|results/qt03/chat_template_llamacpp.jinja"
  "jais3-7b|Jais-3-7B-Q4_K_M.gguf|A|low|jais|32768|8192|-"
)
SHAS="a8caa7fecf38d064f216f66d3d59641c1fbefdca9756af0703f4a872ab852eeb  models/gpu/Jais-3-7B-Q4_K_M.gguf
582453644729b1e1d69cdbc7b37722a06f6ed87b09b135c23468df0591520c00  models/gpu/Fanar-2-27B-Instruct-Q4_K_M.gguf"
# Reproduction: items 1-10 of the paired audit packets (scenario:setup:rep). Grouped by setup for run_v2.py.
REPRO="r14:tool:2 r39:table:2 r28:table:2 r11:table:2 r10:tool:1 r37:tool:1 r09:base:1 r21:tool:2 r27:base:1 r20:tool:2"
mkdir -p "$OUT"

build () {   # $1 dir  $2 commit  $3 targets
  [ -x "$1/build/bin/llama-server" ] && return 0
  echo "== building llama.cpp $2 =="
  [ -d "$1" ] || git clone -q https://github.com/ggml-org/llama.cpp "$1"
  (cd "$1" && git checkout -q "$2" && cmake -B build -DGGML_CUDA=ON -DLLAMA_CURL=OFF -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_CUDA_ARCHITECTURES=native -DLLAMA_USE_PREBUILT_UI=OFF && cmake --build build -j 16 --target $3) || { echo "STOP: llama.cpp $2 did not build (see the lines above)"; exit 1; }
}

sha_ok () { [ -f "models/gpu/$1" ] && echo "$SHAS" | grep " models/gpu/$1\$" | sha256sum -c --status - 2>/dev/null; }

convert () {   # as scripts/run_jt02.sh: the folder name is part of the registered conversion (amendment 3)
  sha_ok "$5" && return 0
  rm -f "models/gpu/$5"
  local hf="models/hf/$6"
  pip install -q -r "$1/requirements/requirements-convert_hf_to_gguf.txt" 2>/dev/null || pip install -q gguf sentencepiece safetensors transformers
  hf download "$2" --revision "$3" --local-dir "$hf" >/dev/null || { echo "STOP: download failed: $2"; exit 1; }
  python3 "$1/convert_hf_to_gguf.py" "$hf" --outtype "$4" --outfile "models/gpu/tmp-$4.gguf" || { echo "STOP: conversion failed"; exit 1; }
  rm -rf "$hf"
  "$1/build/bin/llama-quantize" "models/gpu/tmp-$4.gguf" "models/gpu/$5" Q4_K_M >/dev/null || { echo "STOP: quantize failed"; exit 1; }
  rm -f "models/gpu/tmp-$4.gguf"
}

start_server () {   # $1 build A|F  $2 gguf  $3 window  $4 template file or -
  local ll="$LL_A" tpl=""; [ "$1" = F ] && ll="$LL_F"; [ "$4" != "-" ] && tpl="--chat-template-file $4"
  pkill -f llama-server; sleep 2
  "$ll/build/bin/llama-server" -m "models/gpu/$2" --jinja $tpl -ngl 99 -c "$3" -np 1 --cache-ram 0 --port 8080 > /tmp/server_s2.log 2>&1 9>&- &
  for i in $(seq 1 300); do curl -s localhost:8080/health | grep -q '"ok"' && return 0; sleep 2; done
  echo "STOP: server did not start — last log lines:"; tail -20 /tmp/server_s2.log; return 1
}

selftest () {   # $1 name  $2 episodes file
  local out; out=$(MIQYAS_EPISODES="$2" python3 scripts/test_v2.py 2>&1 | tail -1)
  case "$out" in "all self-tests passed"*) echo "SETUP self-test $1: passed";; *) echo "STOP: self-test $1 failed: $out"; return 1;; esac
}

slice_registered () {
  [ -n "$SLICE_SHA" ] && [ -n "$LINE_SHA" ] && echo "$SLICE_SHA  $SLICE
$LINE_SHA  $LINE" | sha256sum -c --status - 2>/dev/null
}

snapshot () { tar czf jt02_stage2_results.tar.gz.tmp "$OUT" && mv jt02_stage2_results.tar.gz.tmp jt02_stage2_results.tar.gz; }

part () {   # $1 label, then run_v2.py arguments; the server is already up
  local lab="$1"; shift
  [ -f "$OUT/$lab/scorecard.txt" ] && { echo "skip $lab (done)"; return 0; }
  rm -rf "$OUT/$lab"
  echo "$lab start $(date -u +%FT%TZ)" >> "$OUT/timing.txt"
  python3 scripts/run_v2.py --label "$lab" --out-root "$OUT" "$@" > "$OUT/$lab.log" 2>&1 || { echo "STOP: run_v2.py failed in $lab:"; tail -5 "$OUT/$lab.log"; return 1; }
  python3 scripts/score_v2.py "$OUT/$lab" > "$OUT/$lab/scorecard.txt" || { echo "STOP: score_v2.py failed in $lab"; return 1; }
  echo "$lab end $(date -u +%FT%TZ)" >> "$OUT/timing.txt"
  echo "done $lab"; snapshot
}

repro_args () {   # $1 setup -> "<episodes> <max rep>" of the registered items in that setup
  local eps="" maxrep=0 e a r
  for it in $REPRO; do IFS=: read -r e a r <<< "$it"; [ "$a" = "$1" ] || continue
    eps="$eps $e"; [ "$r" -gt "$maxrep" ] && maxrep=$r; done
  echo "$maxrep$eps"
}

case "${1:-}" in
setup)
  pip install -q -U cmake huggingface_hub
  mkdir -p models/gpu; df -h . | tail -1
  build "$LL_F" 9c9074e "llama-server llama-quantize"
  build "$LL_A" 7df8b87 "llama-server"
  convert "$LL_F" QCRI/Fanar-2-27B-Instruct 074005040e9c3511b1c43b4298bef09908285534 bf16 Fanar-2-27B-Instruct-Q4_K_M.gguf fanar-2-27b
  [ -f models/gpu/Jais-3-7B-Q4_K_M.gguf ] || hf download IFM/Jais-3-7B-GGUF Jais-3-7B-Q4_K_M.gguf --local-dir models/gpu >/dev/null \
    || { echo "STOP: download failed: IFM/Jais-3-7B-GGUF"; exit 1; }
  echo "$SHAS" | sha256sum -c - || { echo "STOP: a model file differs from the registered one (amendment first)"; exit 1; }
  { for d in "$LL_F" "$LL_A"; do echo "llama.cpp $(cd "$d" && git rev-parse --short HEAD)"; done
    echo "repo commit $(git rev-parse HEAD)"; echo "$SHAS"
    sha256sum "$PUB" "$SLICE" "$LINE"; } > "$OUT/provenance.txt"
  nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader | tee "$OUT/gpu.txt" | sed 's/^/SETUP gpu /'
  echo "SETUP repo $(git rev-parse --short HEAD)"
  echo "SETUP models: Fanar 2 27B and Jais 3 7B match their registered sha256"
  selftest "Riyadh public and dev" "$PUB" || exit 1
  mkdir -p "$OUT/_check"; cat "$PUB" "$SLICE" > "$OUT/_check/core_plus_slice.jsonl"   # the self-test needs the core scenarios too
  selftest "Riyadh core + prayer slice" "$OUT/_check/core_plus_slice.jsonl" || exit 1
  if slice_registered; then echo "SETUP slice: file and line match their registered sha256"
  else echo "SETUP slice: NOT registered yet (sha256 not set or different): 'slice' will refuse until the registering amendment"; fi
  echo "SETUP OK — next: repro"
  ;;
repro)
  [ -s "$OUT/provenance.txt" ] || { echo "STOP: run setup first"; exit 1; }
  for row in "${PICKS[@]}"; do
    IFS='|' read -r key gguf b eff samp win cap tpl <<< "$row"
    todo=0; for arm in base table tool; do [ -f "$OUT/$key-repro-$arm/scorecard.txt" ] || todo=1; done
    if [ "$todo" = 1 ]; then
      start_server "$b" "$gguf" "$win" "$tpl" || exit 1      # one fresh server per pick for its reproduction
      for arm in base table tool; do
        set -- $(repro_args "$arm"); maxrep=$1; shift
        [ $# -gt 0 ] || continue
        part "$key-repro-$arm" --mode prompted --sampling "$samp" --episodes "$PUB" --split test --only "$@" --arms "$arm" \
          --efforts "$eff" --reps $((maxrep + 1)) --safety-reps 0 --n-predict "$cap" || exit 1
      done
      pkill -f llama-server
    fi
    python3 - "$OUT" "$key" "$REPRO" <<'PY'
import json, sys
out, key, items = sys.argv[1], sys.argv[2], sys.argv[3].split()
got = {}
for arm in ("base", "table", "tool"):
    try:
        for l in open(f"{out}/{key}-repro-{arm}/runs.jsonl", encoding="utf-8"):
            r = json.loads(l); got[(r["episode"], r["arm"], r["rep"])] = r
    except FileNotFoundError:
        pass
have = sum((e, a, int(r)) in got and "error" not in got[(e, a, int(r))] for e, a, r in (i.split(":") for i in items))
print(f"REPRO {key}: {have}/{len(items)} registered items re-run ({len(got)} runs in all); outcomes compared with stage 1 off the pod")
PY
  done
  echo "REPRO DONE — next: slice"
  ;;
slice)
  [ -s "$OUT/provenance.txt" ] || { echo "STOP: run setup first"; exit 1; }
  slice_registered || { echo "STOP: the slice is not registered yet (its sha256 must be set by the registering amendment)"; exit 1; }
  for row in "${PICKS[@]}"; do
    IFS='|' read -r key gguf b eff samp win cap tpl <<< "$row"
    if [ ! -f "$OUT/$key-slice/scorecard.txt" ]; then
      start_server "$b" "$gguf" "$win" "$tpl" || exit 1
      part "$key-slice" --mode prompted --sampling "$samp" --episodes "$SLICE" --split test --arms base table tool \
        --efforts "$eff" --reps 3 --safety-reps 0 --n-predict "$cap" --system-addendum "$LINE" || exit 1
      pkill -f llama-server
    fi
    grep -E "== arm|episode success" "$OUT/$key-slice/scorecard.txt" | paste - - | sed "s/^/SLICE $key /"
  done
  echo "SLICE DONE — next: pack"
  ;;
handoff)   # the Fanar 2 file for the Tier A Mac check (scripts/run_jt02_mac.sh; CSO, 8 Dec): copied, never re-made
  f=models/gpu/Fanar-2-27B-Instruct-Q4_K_M.gguf
  echo "$SHAS" | grep " $f\$" | sha256sum -c --status - || { echo "STOP: $f is missing or differs from the registered file"; exit 1; }
  echo "HANDOFF $f matches its registered sha256 ($(du -h "$f" | cut -f1))"
  echo "HANDOFF on this pod (Connect -> JupyterLab -> Terminal, in job-trials):  runpodctl send $f"
  echo "HANDOFF on the Mac (in the job-trials folder, models/gpu/):  runpodctl receive <the code it prints>"
  echo "HANDOFF the Mac's setup step checks the sha256 again"
  ;;
pack)
  snapshot
  echo "PACKED jt02_stage2_results.tar.gz ($(ls -d "$OUT"/*/ 2>/dev/null | grep -vc _check) parts)"
  ;;
*) echo "usage: bash scripts/run_jt02_stage2.sh {setup|repro|slice|handoff|pack}"; exit 2 ;;
esac
