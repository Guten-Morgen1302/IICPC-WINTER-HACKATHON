#!/bin/bash
# `harness repro` (same script twice, replies compared) for every sample candidate in both modes on the built image.
# Usage: scripts/repro-all.sh   (needs the image `submission`; output under runs/repro-all/)
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SHIM_DIR=""
if ! docker info >/dev/null 2>&1; then
  SHIM_DIR="$(mktemp -d)"; ln -s "$ROOT/scripts/wsl-docker-shim.sh" "$SHIM_DIR/docker"; export PATH="$SHIM_DIR:$PATH"
fi
trap '[ -n "$SHIM_DIR" ] && rm -rf "$SHIM_DIR"' EXIT
OUT="$ROOT/runs/repro-all-$(date +%s)"; mkdir -p "$OUT"
cd "$ROOT/starter-kit" || exit 1
fails=0
for c in 01 02 03 04 05 06; do
  for m in copilot ai_only; do
    python3 -m harness repro --docker-image submission --candidate candidates/candidate_$c --mode $m \
      --script examples/scripts/demo_script.json --out "$OUT/$c-$m" >"$OUT/$c-$m.log" 2>&1
    rc=$?; echo "repro candidate_$c $m exit=$rc"; [ $rc -ne 0 ] && fails=$((fails+1))
  done
done
if [ $fails -eq 0 ]; then echo "REPRO PASS: 12 of 12 identical"; else echo "REPRO FAIL: $fails of 12"; exit 1; fi
