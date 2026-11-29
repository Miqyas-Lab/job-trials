#!/bin/bash
M=$1; PID=$2; THINK=$3
TS=$(date +%Y%m%d_%H%M%S)
LOG="results/raw/q_${PID}_$(echo "$M" | tr ':/' '__')${THINK:+_nothink}_${TS}.txt"
TMP=$(mktemp) || exit 1
trap 'rm -f "$TMP"' EXIT
# the request body is encoded by python3, so quotes or backslashes in a prompt cannot break the JSON
BODY=$(python3 - "$M" "prompts/${PID}.txt" "$THINK" <<'PY'
import json, sys
p = open(sys.argv[2], encoding="utf-8").read().replace("\n", "")
body = {"model": sys.argv[1], "prompt": p, "stream": False, "options": {"num_predict": 500, "temperature": 0.7, "seed": 42}}
if sys.argv[3]:
    body["think"] = False
print(json.dumps(body, ensure_ascii=False))
PY
) || exit 1
curl -s http://localhost:11434/api/generate -d "$BODY" > "$TMP"
echo "=== $PID | $M ${THINK:+think:false} | $TS ===" | tee "$LOG"
cat "$TMP" | tee -a "$LOG"
echo "" | tee -a "$LOG"
