#!/bin/bash
# Warm smoke test: pipe a canned start, notes, suggest, asked, record, notes, report sequence into the
# already-built image (no rebuild, no network) and diff the replies against tests/fixtures/smoke/expected.jsonl.
#
#   scripts/smoke.sh            diff against expected, print PASS or FAIL
#   scripts/smoke.sh --update   rewrite expected.jsonl from the current image (review the diff in git)
#
# Works in WSL (uses the docker shim) and anywhere `docker` works.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${IMAGE:-submission}"
FIX="$ROOT/tests/fixtures/smoke"
SHIM_DIR=""
if ! docker info >/dev/null 2>&1; then
  SHIM_DIR="$(mktemp -d)"; ln -s "$ROOT/scripts/wsl-docker-shim.sh" "$SHIM_DIR/docker"; export PATH="$SHIM_DIR:$PATH"
fi
trap '[ -n "$SHIM_DIR" ] && rm -rf "$SHIM_DIR"' EXIT
docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "FAIL smoke: image '$IMAGE' not found"; echo "fix: run scripts/gate.sh 1 (or docker build -t $IMAGE .)"; exit 1; }

OUT="$(mktemp)"
docker run --rm -i --network none --pull never -v "$FIX":/data:ro "$IMAGE" <"$FIX/requests.jsonl" >"$OUT" 2>/dev/null
rc=$?
if [ $rc -ne 0 ]; then echo "FAIL smoke: container exited $rc"; exit 1; fi
if [ "${1:-}" = "--update" ]; then cp "$OUT" "$FIX/expected.jsonl"; echo "updated $FIX/expected.jsonl"; exit 0; fi
if diff <(tr -d '\r' <"$FIX/expected.jsonl") <(tr -d '\r' <"$OUT") >/dev/null; then
  echo "PASS smoke: $(wc -l <"$OUT" | tr -d ' ') replies match expected.jsonl"
else
  echo "FAIL smoke: replies differ from expected.jsonl"; diff <(tr -d '\r' <"$FIX/expected.jsonl") <(tr -d '\r' <"$OUT") | head -10
  echo "fix: if the change is intended run scripts/smoke.sh --update and review the diff"; exit 1
fi
