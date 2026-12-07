#!/bin/bash
# miqyas · qt-06 — the exam01 re-test at higher precision, Quick Trial (trials/qt-06-exam01-precision.yaml).
# The original: prompts/p1.txt, qwen3:8b through Ollama 0.32.14 with thinking off, 4-bit default, one sample on the
# Mac mini M4, 20 Aug 2026 (results/raw/m4_q_p1_qwen3_8b_nothink_20260820_022041.txt, request from quality.sh).
# Here: three precisions (qwen3:8b 4-bit control, qwen3:8b-q8_0, qwen3:8b-fp16) x three setups (original request;
# maker non-thinking; maker thinking) x 20 seeds (42, then 1-19) = 180 samples; pilot at seed 1000, never scored.
# Pod: RTX 4090, any CUDA template, CONTAINER/VOLUME DISK >= 50 GB. Run every long step DETACHED:
#   setsid nohup bash scripts/run_qt06.sh setup > qt06_setup.log 2>&1 < /dev/null &   (~25 min: Ollama + ~30 GB pulls)
#        -> share the SETUP and TEMPLATE lines; the thinking-switch result is registered by amendment before the pilot
#   setsid nohup bash scripts/run_qt06.sh pilot > qt06_pilot.log 2>&1 < /dev/null &   (~5 min) -> share the PILOT lines
#   setsid nohup bash scripts/run_qt06.sh test  > qt06_test.log  2>&1 < /dev/null &   (~1-3 h, 180 samples)
#   bash scripts/run_qt06.sh pack
# Watch progress:  ls results/qt06/*/*/ | grep -c json   (180 = done)
# Is it alive?  ps aux | grep -c "[r]un_qt06.sh"   (1 or more = running);  ollama ps  (a model loaded);
#               ls -t results/qt06/*/*/*.json | head -1   (the newest sample's time, not only the last log line)
# A sample already on disk is never run again, so any step can be re-run after a lost connection; qt06_results.tar.gz
# is rewritten after each finished level and setup.
set -u
cd "$(dirname "$0")/.."
exec 9> /tmp/run_qt06.lock
if ! flock -n 9; then echo "Another run_qt06.sh is already running — not starting a second one."; exit 1; fi
OUT="results/qt06"
OLLAMA_VERSION="0.32.14"
OLLAMA_SHA256="c620917a71e146ab3a7f893084f066069c4c65d144ef8379a91c3cbe8b27de8f"   # ollama-linux-amd64.tar.zst, v0.32.14 sha256sum.txt
URL="${OLLAMA_URL:-http://localhost:11434}"
LEVELS=("q4:qwen3:8b" "q8_0:qwen3:8b-q8_0" "fp16:qwen3:8b-fp16")   # label:tag, in run order (largest pull last)
SETUPS=("original" "maker_nothink" "maker_thinking")               # in run order within each level
SEEDS=(42 $(seq 1 19))
PILOT_SEED=1000
Q8_ID="e56358ca25dd"         # registered: ollama list ID of qwen3:8b-q8_0
F16_BLOB="8a571487237a"      # registered: weights blob of qwen3:8b-fp16
mkdir -p "$OUT"
BODY_FILE=$(mktemp) || exit 1
trap 'rm -f "$BODY_FILE"' EXIT

serve () {
  curl -s "$URL/api/version" >/dev/null && return 0
  OLLAMA_HOST=127.0.0.1:11434 nohup ollama serve > /tmp/ollama_qt06.log 2>&1 9>&- &
  for i in $(seq 1 60); do curl -s "$URL/api/version" >/dev/null && return 0; sleep 2; done
  echo "ollama did not start — last log lines:"; tail -20 /tmp/ollama_qt06.log; return 1
}

body () {   # the request for one sample: the original's for "original", the maker's options for the other two
  python3 - "$1" "$2" "$3" > "$BODY_FILE" <<'PY'
import json, sys
tag, setup, seed = sys.argv[1], sys.argv[2], int(sys.argv[3])
p = open("prompts/p1.txt", encoding="utf-8").read().replace("\n", "")   # quality.sh: tr -d '\n'
opts = {"original": {"num_predict": 500, "temperature": 0.7, "seed": seed},
        "maker_nothink": {"num_predict": 500, "temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0, "seed": seed},
        "maker_thinking": {"num_predict": 8192, "num_ctx": 16384, "temperature": 0.6, "top_p": 0.95, "top_k": 20,
                           "min_p": 0, "seed": seed}}[setup]
print(json.dumps({"model": tag, "prompt": p, "stream": False, "options": opts, "think": setup == "maker_thinking"},
                 ensure_ascii=False))
PY
}

one () {   # one sample: a header line, then Ollama's JSON, as quality.sh wrote the original
  local label=$1 tag=$2 setup=$3 seed=$4 f=$5
  [ -s "$f" ] && return 0
  mkdir -p "$(dirname "$f")"
  body "$tag" "$setup" "$seed" || return 1
  local r; r=$(curl -s --max-time 1800 "$URL/api/generate" -d @"$BODY_FILE") || return 1
  echo "$r" | python3 -c "import json,sys; d=json.load(sys.stdin); assert d.get('done') and 'response' in d" 2>/dev/null \
    || { echo "sample $label $setup s$seed failed: ${r:0:300}"; return 1; }
  { echo "=== p1 | $tag $setup seed:$seed | $(date -u +%Y%m%dT%H%M%SZ) ==="; echo "$r"; } > "$f.tmp" && mv "$f.tmp" "$f"
}

digests () {   # every layer of each tag's manifest, the manifest digest (ollama list's ID) and the tag parameters
  python3 - "${LEVELS[@]}" <<'PY'
import hashlib, json, os, sys
root = os.environ.get("OLLAMA_MODELS", os.path.expanduser("~/.ollama/models"))
for lv in sys.argv[1:]:
    label, tag = lv.split(":", 1)
    name, ver = tag.split(":")
    path = os.path.join(root, "manifests", "registry.ollama.ai", "library", name, ver)
    raw = open(path, "rb").read()
    print(f"DIGEST {label} {tag} manifest sha256:{hashlib.sha256(raw).hexdigest()}")
    for layer in json.loads(raw).get("layers", []):
        print(f"DIGEST {label} {tag} {layer['mediaType'].rsplit('.', 1)[-1]} {layer['digest']}")
PY
}

pack () { tar czf qt06_results.tar.gz "$OUT" && echo "PACKED qt06_results.tar.gz ($(ls "$OUT"/*/*/*.json 2>/dev/null | grep -vc /pilot/) samples)"; }

case "${1:-}" in
  setup)
    if ! ollama --version 2>/dev/null | grep -q "$OLLAMA_VERSION"; then
      command -v zstd >/dev/null || (apt-get update -q && apt-get install -y -q zstd curl)
      # the release tarball, checked against the sha256 in the release's sha256sum.txt before anything is unpacked
      curl -fsSL -o /tmp/ollama-linux-amd64.tar.zst \
        "https://github.com/ollama/ollama/releases/download/v${OLLAMA_VERSION}/ollama-linux-amd64.tar.zst" || exit 1
      echo "$OLLAMA_SHA256  /tmp/ollama-linux-amd64.tar.zst" | sha256sum -c - \
        || { echo "STOP: ollama tarball sha256 does not match"; exit 1; }
      tar --zstd -xf /tmp/ollama-linux-amd64.tar.zst -C /usr/local || exit 1
    fi
    serve || exit 1
    for lv in "${LEVELS[@]}"; do ollama pull "${lv#*:}" || exit 1; done
    {
      echo "SETUP ollama $(curl -s "$URL/api/version")"
      echo "SETUP gpu $(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader 2>/dev/null || echo none)"
      for lv in "${LEVELS[@]}"; do ollama list | awk -v t="${lv#*:}" '$1==t {print "SETUP model", $1, $2, $3 $4}'; done
    } | tee "$OUT/setup.txt"
    digests | tee "$OUT/models_sha256.txt"
    for lv in "${LEVELS[@]}"; do
      ollama show "${lv#*:}" --parameters > "$OUT/params_${lv%%:*}.txt" 2>&1
      ollama show "${lv#*:}" --template > "$OUT/template_${lv%%:*}.txt" 2>&1
    done
    {
      for lv in "${LEVELS[@]}"; do
        echo "TEMPLATE ${lv%%:*} reads: $(grep -o '\.Think[A-Za-z]*\|IsThinkSet' "$OUT/template_${lv%%:*}.txt" | sort -u | tr '\n' ' ')"
      done
      cmp -s "$OUT/params_q4.txt" "$OUT/params_q8_0.txt" && cmp -s "$OUT/params_q4.txt" "$OUT/params_fp16.txt" \
        && echo "SETUP params: the same at all three levels" || echo "STOP: the tag parameters differ between levels"
      ollama list | awk -v t="qwen3:8b-q8_0" '$1==t {print $2}' | grep -qx "$Q8_ID" \
        && echo "SETUP q8_0 ID matches the registered $Q8_ID" || echo "STOP: the q8_0 model ID is not the registered $Q8_ID"
      grep "fp16 qwen3:8b-fp16 model sha256:$F16_BLOB" "$OUT/models_sha256.txt" >/dev/null \
        && echo "SETUP fp16 weights blob matches the registered $F16_BLOB" || echo "STOP: the fp16 weights blob is not the registered $F16_BLOB"
    } | tee "$OUT/template_check.txt"
    ;;
  pilot)
    serve || exit 1
    [ -s "$OUT/template_check.txt" ] || { echo "STOP: run setup first (no template check)"; exit 1; }
    grep -q "^STOP" "$OUT/template_check.txt" && { echo "STOP: setup recorded a stop (see $OUT/template_check.txt)"; exit 1; }
    for lv in "${LEVELS[@]}"; do
      for st in "${SETUPS[@]}"; do one "${lv%%:*}" "${lv#*:}" "$st" "$PILOT_SEED" "$OUT/pilot/${lv%%:*}__$st.json" || exit 1; done
      echo "PILOT GPU ${lv%%:*}: $(ollama ps | awk -v t="${lv#*:}" '$1==t')"
    done
    python3 - "$OUT/pilot" "$OLLAMA_VERSION" "$(curl -s "$URL/api/version")" <<'PY'
import glob, json, os, sys
folder, want, got = sys.argv[1], sys.argv[2], sys.argv[3]
print("PILOT CHECK ollama version", "ok" if want in got else f"FAIL ({got})")
rows, ok = {}, True
for f in sorted(glob.glob(os.path.join(folder, "*.json"))):
    level, setup = os.path.basename(f)[:-5].split("__", 1)
    d = json.loads(open(f, encoding="utf-8").read().split("\n", 1)[1])
    think = (d.get("thinking") or "").strip()
    rows[(level, setup)] = d.get("prompt_eval_count")
    good = bool(d.get("response", "").strip()) and (bool(think) if setup == "maker_thinking" else not think)
    ok &= good
    print(f"PILOT CHECK {level} {setup}: prompt {d.get('prompt_eval_count')} eval {d.get('eval_count')} "
          f"done {d.get('done_reason')} thinking {len(think)} chars response {len(d.get('response', ''))} chars"
          f" -> {'ok' if good else 'FAIL'}")
off = {k: v for k, v in rows.items() if k[1] != "maker_thinking"}
print("PILOT CHECK first prompt 77 in the two off setups:", "ok" if set(off.values()) == {77} else f"FAIL {off}")
th = {k: v for k, v in rows.items() if k[1] == "maker_thinking"}
print("PILOT CHECK thinking-setup prompt equal across levels:", "ok" if len(set(th.values())) == 1 else f"FAIL {th}")
print("PILOT CHECK cells:", len(rows), "of 9", "-> ok" if len(rows) == 9 and ok else "-> FAIL")
PY
    ;;
  test)
    serve || exit 1
    grep -q "^STOP" "$OUT/template_check.txt" 2>/dev/null && { echo "STOP: setup recorded a stop"; exit 1; }
    for lv in "${LEVELS[@]}"; do
      for st in "${SETUPS[@]}"; do
        for s in "${SEEDS[@]}"; do one "${lv%%:*}" "${lv#*:}" "$st" "$s" "$OUT/${lv%%:*}/$st/s$s.json" || exit 1; done
        echo "PART ${lv%%:*} $st done: $(ls "$OUT/${lv%%:*}/$st"/*.json | wc -l) samples"; pack
      done
      ollama stop "${lv#*:}" >/dev/null 2>&1   # unload before the next level
    done
    ;;
  pack) pack ;;
  *) echo "usage: bash scripts/run_qt06.sh setup|pilot|test|pack"; exit 2 ;;
esac
