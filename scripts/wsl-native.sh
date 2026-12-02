#!/bin/bash
# Native (no Docker) harness matrix in WSL/Linux: 6 candidates x 2 modes, rank, repro, using --cmd.
# Faster than gate.sh; use it while developing. Output: runs/native/ (gitignored).
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$ROOT/runs/native-$(date +%s)"
mkdir -p "$OUT"
CMD="env PYTHONPATH='$ROOT' python3 -m evidence_engine"
cd "$ROOT/starter-kit" || exit 1
SCRIPT=examples/scripts/demo_script.json
fails=0
for c in 01 02 03 04 05 06; do
  for m in copilot ai_only; do
    python3 -m harness run --cmd "$CMD" --candidate candidates/candidate_$c --mode $m --script $SCRIPT --out "$OUT/$c-$m" >"$OUT/$c-$m.log" 2>&1
    rc=$?
    echo "candidate_$c $m exit=$rc"
    if [ $rc -ne 0 ]; then fails=$((fails+1)); fi
  done
done
for c in 01 02 03 04 05 06; do
  python3 -m harness run --cmd "$CMD" --candidate candidates/candidate_$c --job-description ranking/job_description.md --script $SCRIPT --out "$OUT/rk-$c" >"$OUT/rk-$c.log" 2>&1 || fails=$((fails+1))
done
python3 -m harness rank --cmd "$CMD" --runs "$OUT"/rk-0{1,2,3,4,5,6} --out "$OUT/ranking" >"$OUT/ranking.log" 2>&1
echo "rank exit=$?"
python3 -m harness repro --cmd "$CMD" --script $SCRIPT --out "$OUT/repro" >"$OUT/repro.log" 2>&1
echo "repro exit=$?"; tail -1 "$OUT/repro.log"
if [ $fails -eq 0 ]; then echo "NATIVE PASS"; else echo "NATIVE FAIL: $fails runs failed (see $OUT)"; exit 1; fi
