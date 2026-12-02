#!/bin/bash
# Run the whole pytest suite inside the pinned submission environment (Python 3.11, Debian git).
# Needs network once to install pytest into the test image. Works in WSL (docker shim) or anywhere docker works.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SHIM_DIR=""
if ! docker info >/dev/null 2>&1; then
  SHIM_DIR="$(mktemp -d)"; ln -s "$ROOT/scripts/wsl-docker-shim.sh" "$SHIM_DIR/docker"; export PATH="$SHIM_DIR:$PATH"
fi
trap '[ -n "$SHIM_DIR" ] && rm -rf "$SHIM_DIR"' EXIT
docker info >/dev/null 2>&1 || { echo "FAIL test-in-docker: docker is not reachable"; echo "fix: start Docker Desktop"; exit 1; }
docker build -q -f "$ROOT/Dockerfile.test" -t submission-tests "$ROOT" >/dev/null || { echo "FAIL test-in-docker: test image build failed"; exit 1; }
docker run --rm submission-tests
