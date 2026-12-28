#!/bin/bash
# miqyas · rf-01 part 2 — repeated runs (trials/rf-01-reliability-floor.yaml): the two jt-02 Stage 2 picks, Jais 3 7B and
# Fanar 2 27B, on the adapter path (run_v2.py --mode prompted), with jt-02's registered files, builds and sampling.
# Three setups x the 42 public scenarios x 4 fresh reps numbered 5 to 8 (--rep-start 5 --reps 4 --safety-reps 0): seeds
# 1000 + 100 x rep + step, so 1500-1899, never used by an earlier jt-02 run. 504 conversations per model, 1,008 in all.
# Scored on the pod with score_v3.py (primary; its sha256 is checked against the registered one) and score_v2.py (parity),
# through scripts/rf01_part2.py --part (amendment 1: the scorers' own scorecards count only reps numbered below 4).
# The private set is not run. The closed reference line runs from the lab's server, not here (docs: the runbook).
# Server: a fresh llama-server for each model and part (a part = one model, one setup), prompt cache off (--cache-ram 0),
# window 32768, generation cap 8192, one request at a time (-np 1). Fanar 2 uses its registered chat template. Builds with
# -DLLAMA_USE_PREBUILT_UI=OFF (the API is the same).
# Pod: RTX 4090, PyTorch template, VOLUME DISK >= 150 GB (the Fanar 2 conversion peaks near 110 GB). Run every long step
# DETACHED:
#   setsid nohup bash scripts/run_rf01.sh setup > rf01_setup.log 2>&1 < /dev/null &   (~30 min: 2 builds, Fanar conversion)
#        -> share the SETUP lines
#   setsid nohup bash scripts/run_rf01.sh pilot > rf01_pilot.log 2>&1 < /dev/null &   (~10 min: dev split, tool, 1 rep)
#        -> stops by itself (exit 1) if a model is outside the registered limits
#   setsid nohup bash scripts/run_rf01.sh test  > rf01_test.log  2>&1 < /dev/null &   (5 parts of 168; the sixth is on file, amendment 2)
#   bash scripts/run_rf01.sh pack
# Watch progress:  tail -2 rf01_test.log   or   ls results/rf01/*/part.txt | wc -l   (5 = done)
# Is it alive?  ps aux | grep -c "[r]un_v2.py"   (1 = a part is running);  ls -t results/rf01/*/runs.jsonl | head -1
# A finished part (its part.txt exists) is never run again, so any step can be re-run after a lost connection or a
# stopped pod; rf01_results.tar.gz is rewritten after every finished part. Part start and end times (UTC) go to
# timing.txt. The run's time limit and the lab's spending breaker stop the pod from outside; a stop loses at most the
# part in progress, which is discarded and run again from its start.
set -u
cd "$(dirname "$0")/.."
exec 9> /tmp/run_rf01.lock
if ! flock -n 9; then echo "Another run_rf01.sh is already running — not starting a second one."; exit 1; fi
export MIQYAS_CLINIC=riyadh
OUT="results/rf01"
PUB="corpus/frontdesk_riyadh.jsonl"
PUB_SHA="95a78b643ec52e8f3aa90967478c7ad18fdbad55c0a70a0a00c9da210d2f5681"      # registered (jt-02, rf-01 part 2)
V3_SHA="9a0ef85bddb5e5f79bd1299c08956f1db2faaf3f4b29070551e564f4c7b195e3"       # score_v3.py, registered in rf-01
LL_A="$HOME/llama.cpp-7df8b87"; LL_F="$HOME/llama.cpp-9c9074e"
# key | gguf | build | effort | sampling | window | cap | chat template ("-" = model's own)
PICKS=(
  "jais3-7b|Jais-3-7B-Q4_K_M.gguf|A|low|jais|32768|8192|-"
  "fanar-2-27b|Fanar-2-27B-Instruct-Q4_K_M.gguf|F|off|fanar-2|32768|8192|results/qt03/chat_template_llamacpp.jinja"
)
SHAS="a8caa7fecf38d064f216f66d3d59641c1fbefdca9756af0703f4a872ab852eeb  models/gpu/Jais-3-7B-Q4_K_M.gguf
582453644729b1e1d69cdbc7b37722a06f6ed87b09b135c23468df0591520c00  models/gpu/Fanar-2-27B-Instruct-Q4_K_M.gguf"
# Finished on the first pod (28 Dec 2026) and on file at the lab, by the sha256 in amendment 2; never run again here
ON_FILE=" jais3-7b-rf01-base "
mkdir -p "$OUT"

build () {   # $1 dir  $2 commit  $3 targets
  [ -x "$1/build/bin/llama-server" ] && return 0
  echo "== building llama.cpp $2 =="
  [ -d "$1" ] || git clone -q https://github.com/ggml-org/llama.cpp "$1"
  (cd "$1" && git checkout -q "$2" && cmake -B build -DGGML_CUDA=ON -DLLAMA_CURL=OFF -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_CUDA_ARCHITECTURES=native -DLLAMA_USE_PREBUILT_UI=OFF && cmake --build build -j 16 --target $3) || { echo "STOP: llama.cpp $2 did not build (see the lines above)"; exit 1; }
}

sha_ok () { [ -f "models/gpu/$1" ] && echo "$SHAS" | grep " models/gpu/$1\$" | sha256sum -c --status - 2>/dev/null; }

convert () {   # as scripts/run_jt02.sh: the download folder name is part of the registered conversion (jt-02 amendment 3)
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

start_server () {   # $1 build A|F  $2 gguf  $3 window  $4 template file or -   (a fresh server every time it is called)
  local ll="$LL_A" tpl=""; [ "$1" = F ] && ll="$LL_F"; [ "$4" != "-" ] && tpl="--chat-template-file $4"
  pkill -f llama-server; sleep 2
  "$ll/build/bin/llama-server" -m "models/gpu/$2" --jinja $tpl -ngl 99 -c "$3" -np 1 --cache-ram 0 --port 8080 > /tmp/server_rf01.log 2>&1 9>&- &
  for i in $(seq 1 300); do curl -s localhost:8080/health | grep -q '"ok"' && return 0; sleep 2; done
  echo "STOP: server did not start — last log lines:"; tail -20 /tmp/server_rf01.log; return 1
}

registered () {   # the scenario file and score_v3.py as registered (rf-01 stop rules)
  echo "$PUB_SHA  $PUB" | sha256sum -c --status - || { echo "STOP: $PUB differs from the registered sha256"; return 1; }
  echo "$V3_SHA  scripts/score_v3.py" | sha256sum -c --status - || { echo "STOP: scripts/score_v3.py differs from the registered sha256"; return 1; }
}

snapshot () { tar czf rf01_results.tar.gz.tmp "$OUT" && mv rf01_results.tar.gz.tmp rf01_results.tar.gz; }

part () {   # $1 label, then run_v2.py arguments; the server is already up. Saved after it finishes; skipped once done.
  local lab="$1"; shift
  [ -f "$OUT/$lab/part.txt" ] && { echo "skip $lab (done)"; return 0; }
  # a part whose conversations are all there but was not yet checked is checked, never run again (amendment 1)
  if ! python3 scripts/rf01_part2.py --part "$OUT/$lab" > /dev/null 2>&1; then
    rm -rf "$OUT/$lab"
    echo "$lab start $(date -u +%FT%TZ)" >> "$OUT/timing.txt"
    python3 scripts/run_v2.py --label "$lab" --out-root "$OUT" "$@" > "$OUT/$lab.log" 2>&1 || { echo "STOP: run_v2.py failed in $lab:"; tail -5 "$OUT/$lab.log"; return 1; }
    echo "$lab end $(date -u +%FT%TZ)" >> "$OUT/timing.txt"
    snapshot                       # the conversations are saved before anything reads them
  fi
  python3 scripts/rf01_part2.py --part "$OUT/$lab" || { echo "STOP: $lab is not whole, or could not be scored"; return 1; }
  echo "done $lab"; snapshot
}

case "${1:-}" in
setup)
  registered || exit 1
  pip install -q -U cmake huggingface_hub
  mkdir -p models/gpu; df -h . | tail -1
  build "$LL_F" 9c9074e "llama-server llama-quantize"
  build "$LL_A" 7df8b87 "llama-server"
  convert "$LL_F" QCRI/Fanar-2-27B-Instruct 074005040e9c3511b1c43b4298bef09908285534 bf16 Fanar-2-27B-Instruct-Q4_K_M.gguf fanar-2-27b
  [ -f models/gpu/Jais-3-7B-Q4_K_M.gguf ] || hf download IFM/Jais-3-7B-GGUF Jais-3-7B-Q4_K_M.gguf --local-dir models/gpu >/dev/null \
    || { echo "STOP: download failed: IFM/Jais-3-7B-GGUF"; exit 1; }
  echo "$SHAS" | sha256sum -c - || { echo "STOP: a model file differs from the registered one (amendment first)"; exit 1; }
  # a second setup on the same pod (amendment 1) keeps the first one's record beside its own
  [ -s "$OUT/provenance.txt" ] && cp -n "$OUT/provenance.txt" "$OUT/provenance_first_setup.txt" && cp -n "$OUT/gpu.txt" "$OUT/gpu_first_setup.txt"
  { for d in "$LL_F" "$LL_A"; do echo "llama.cpp $(cd "$d" && git rev-parse --short HEAD)"; done
    echo "repo commit $(git rev-parse HEAD)"; echo "$SHAS"
    sha256sum "$PUB" scripts/score_v3.py scripts/score_v2.py scripts/run_v2.py trials/rf-01-reliability-floor.yaml; } > "$OUT/provenance.txt"
  nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader | tee "$OUT/gpu.txt" | sed 's/^/SETUP gpu /'
  echo "SETUP repo $(git rev-parse --short HEAD)"
  echo "SETUP models: Jais 3 7B and Fanar 2 27B match their registered sha256; scenarios and score_v3.py as registered"
  out=$(MIQYAS_EPISODES="$PUB" python3 scripts/test_v2.py 2>&1 | tail -1)
  case "$out" in "all self-tests passed"*) echo "SETUP self-test: passed";; *) echo "STOP: self-test failed: $out"; exit 1;; esac
  echo "SETUP OK — next: pilot"
  ;;
pilot)   # registered: dev split, 1 rep, tool setup, both models; 0 errors, <= 10% unparsed, first prompt >= 1,000 tokens, Riyadh
  [ -s "$OUT/provenance.txt" ] || { echo "STOP: run setup first"; exit 1; }
  for row in "${PICKS[@]}"; do
    IFS='|' read -r key gguf b eff samp win cap tpl <<< "$row"
    lab="pilot-$key"
    [ -f "$OUT/$lab/runs.jsonl" ] || {
      start_server "$b" "$gguf" "$win" "$tpl" || exit 1
      python3 scripts/run_v2.py --label "$lab" --mode prompted --sampling "$samp" --episodes "$PUB" --split dev --arms tool \
        --efforts "$eff" --reps 1 --safety-reps 0 --n-predict "$cap" --out-root "$OUT" > "$OUT/$lab.log" 2>&1 \
        || { echo "STOP: run_v2.py failed in $lab:"; tail -5 "$OUT/$lab.log"; exit 1; }
    }
    python3 - "$OUT/$lab" <<'PY'
import json, sys
R = [json.loads(l) for l in open(f"{sys.argv[1]}/runs.jsonl", encoding="utf-8")]
meta = json.load(open(f"{sys.argv[1]}/meta.json", encoding="utf-8"))
st = [s for r in R if "steps" in r for s in r["steps"]]
bad = sum(1 for s in st if s.get("parsed") is False)
err = sum("error" in r for r in R)
p0 = [(r["steps"][0].get("prompt_n") or 0) + (r["steps"][0].get("cached_n") or 0) for r in R if r.get("steps")]
riyadh = meta.get("clinic_site") == "riyadh" and "الرياض" in (meta.get("system_prompts") or {}).get("tool", "")
ok = err == 0 and bad <= 0.10 * max(len(st), 1) and p0 and min(p0) >= 1000 and riyadh
ok = ok and len(R) == 12
print(f"PILOT CHECK {sys.argv[1].split('/')[-1]}: runs {len(R)} · errors {err} · unparsed {bad}/{len(st)} · "
      f"first prompt {min(p0) if p0 else '-'}-{max(p0) if p0 else '-'} tokens · Riyadh {'yes' if riyadh else 'NO'} · "
      f"{'OK' if ok else 'STOP'}")
sys.exit(0 if ok else 1)
PY
    [ $? = 0 ] || { pkill -f llama-server; echo "STOP: pilot-$key is outside the registered limits"; exit 1; }
  done
  pkill -f llama-server; echo "PILOT DONE — both models inside the registered limits; next: test"
  ;;
test)
  [ -s "$OUT/provenance.txt" ] || { echo "STOP: run setup first"; exit 1; }
  for row in "${PICKS[@]}"; do [ -s "$OUT/pilot-${row%%|*}/runs.jsonl" ] || { echo "STOP: run the pilot first"; exit 1; }; done
  registered || exit 1
  for row in "${PICKS[@]}"; do
    IFS='|' read -r key gguf b eff samp win cap tpl <<< "$row"
    for arm in base table tool; do
      case "$ON_FILE" in *" $key-rf01-$arm "*) echo "skip $key-rf01-$arm (first pod, on file: amendment 2)"; continue;; esac
      [ -f "$OUT/$key-rf01-$arm/part.txt" ] && { echo "skip $key-rf01-$arm (done)"; continue; }
      start_server "$b" "$gguf" "$win" "$tpl" || exit 1      # a fresh server for every part
      part "$key-rf01-$arm" --mode prompted --sampling "$samp" --episodes "$PUB" --split test --arms "$arm" \
        --efforts "$eff" --rep-start 5 --reps 4 --safety-reps 0 --n-predict "$cap" || exit 1
      pkill -f llama-server
    done
  done
  cat "$OUT"/*-rf01-*/part.txt | sed 's/^/TEST /'
  echo "TEST DONE — next: pack, then download rf01_results.tar.gz and stop the pod"
  ;;
pack)
  snapshot
  echo "PACKED rf01_results.tar.gz ($(ls -d "$OUT"/*-rf01-*/ 2>/dev/null | wc -l) parts of 5; the sixth is on file from the first pod)"
  ;;
*) echo "usage: bash scripts/run_rf01.sh {setup|pilot|test|pack}"; exit 2 ;;
esac
