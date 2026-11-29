#!/bin/bash
M=$1; PID=$2
TS=$(date +%Y%m%d_%H%M%S)
mkdir -p results/raw
LOG="results/raw/w2_${PID}_${M}_${TS}.json"
# the request body is encoded by python3, so quotes or backslashes in a prompt cannot break the JSON
BODY=$(python3 - "$M" "prompts/${PID}.txt" <<'PY'
import json, sys
p = open(sys.argv[2], encoding="utf-8").read().replace("\n", "")
print(json.dumps({"model": sys.argv[1], "prompt": p, "stream": False,
                  "options": {"num_predict": 500, "temperature": 0.7, "seed": 42}}, ensure_ascii=False))
PY
) || exit 1
curl -s http://localhost:11434/api/generate -d "$BODY" > "$LOG"
echo "=== $PID | $M ==="
grep -o '"response":"[^"]*"' "$LOG" | head -c 2000
echo
echo "--- $(grep -o '"eval_count":[0-9]*' "$LOG") | $(grep -o '"done_reason":"[^"]*"' "$LOG") ---"
