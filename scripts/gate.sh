#!/bin/bash
# Gate runner: scripts/gate.sh N
# Docker preflight, build, offline harness matrix (6 candidates x 2 modes, rank, repro) on the BUILT image,
# tag submission:gateN, one PASS or FAIL summary naming the failing step. Run inside WSL or Linux.
# Output (gitignored): runs/gateN/
set -u
N="${1:-}"
[ -n "$N" ] || { echo "usage: scripts/gate.sh N"; exit 2; }
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KIT="$ROOT/starter-kit"
OUT="$ROOT/runs/gate$N"
SHIM_DIR=""
trap '[ -n "$SHIM_DIR" ] && rm -rf "$SHIM_DIR"' EXIT
step() { STEP="$1"; echo "== $1"; }
die() { echo "GATE $N FAIL at step '$STEP': $1"; [ -n "${2:-}" ] && echo "fix: $2"; exit 1; }

step "preflight (docker)"
if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
  SHIM_DIR="$(mktemp -d)"; ln -s "$ROOT/scripts/wsl-docker-shim.sh" "$SHIM_DIR/docker"; export PATH="$SHIM_DIR:$PATH"
fi
docker info >/dev/null 2>&1 || die "docker is not reachable" "start Docker Desktop and wait for it, then rerun"
command -v python3 >/dev/null || die "python3 not found" "install python3 (the harness needs it)"

step "build"
mkdir -p "$ROOT/runs"; START=$(date +%s)
docker build -t submission -t "submission:gate$N" "$ROOT" >"$ROOT/runs/build.log" 2>&1 || { tail -15 "$ROOT/runs/build.log"; die "docker build failed (log: runs/build.log)" "fix the error above"; }
echo "build ok in $(( $(date +%s) - START )) s"

step "smoke"
"$ROOT/scripts/smoke.sh" || die "smoke failed" "see the diff above"

rm -rf "$OUT"; mkdir -p "$OUT"
cd "$KIT" || die "kit folder missing"
SCRIPT=examples/scripts/demo_script.json
fails=0
step "harness matrix (6 candidates x 2 modes)"
for c in 01 02 03 04 05 06; do
  for m in copilot ai_only; do
    python3 -m harness run --docker-image submission --candidate candidates/candidate_$c --mode $m --script $SCRIPT --out "$OUT/$c-$m" >"$OUT/$c-$m.log" 2>&1
    rc=$?; echo "candidate_$c $m exit=$rc"; [ $rc -ne 0 ] && { fails=$((fails+1)); tail -5 "$OUT/$c-$m.log"; }
  done
done
[ $fails -eq 0 ] || die "$fails of 12 interviews did not exit 0" "read runs/gate$N/<candidate>-<mode>.log"

step "rank"
for c in 01 02 03 04 05 06; do
  python3 -m harness run --docker-image submission --candidate candidates/candidate_$c --job-description ranking/job_description.md --script $SCRIPT --out "$OUT/rk-$c" >"$OUT/rk-$c.log" 2>&1 || die "ranking prep for candidate_$c failed" "read runs/gate$N/rk-$c.log"
done
python3 -m harness rank --docker-image submission --runs "$OUT"/rk-0{1,2,3,4,5,6} --out "$OUT/ranking" >"$OUT/ranking.log" 2>&1 || { tail -8 "$OUT/ranking.log"; die "rank failed" "read runs/gate$N/ranking.log"; }
echo "rank exit=0"

step "repro"
python3 -m harness repro --docker-image submission --script $SCRIPT --out "$OUT/repro" >"$OUT/repro.log" 2>&1 || { tail -8 "$OUT/repro.log"; die "repro runs differ or failed" "read runs/gate$N/repro.log"; }
tail -2 "$OUT/repro.log"

echo "GATE $N PASS: build, smoke, 12 interviews, rank, repro all exit 0; image tagged submission:gate$N ($(( $(date +%s) - START )) s)"
