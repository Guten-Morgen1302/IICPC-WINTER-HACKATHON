#!/bin/bash
# WSL shim named `docker`: calls Windows docker.exe and translates `-v <host>:<ctr>` host paths
# from /mnt/c/... to C:\... so the kit harness can use --docker-image from WSL without
# changing Docker Desktop settings.
#
#   scripts/wsl-docker-shim.sh --self-test     check the setup, prints PASS or FAIL with the fix
#   ln -s "$PWD/scripts/wsl-docker-shim.sh" /some/bin/docker    use it as `docker`

DOCKER_EXE="${DOCKER_EXE:-/mnt/c/Program Files/Docker/Docker/resources/bin/docker.exe}"

translate() {
  # echo the translated argument list, one per line (used by the self-test and by the exec below)
  local args=() spec host rest
  while [ $# -gt 0 ]; do
    if [ "$1" = "-v" ] && [ $# -ge 2 ]; then
      spec="$2"; host="${spec%%:/*}"; rest="${spec#"$host"}"
      args+=("-v" "$(wslpath -w "$host")$rest"); shift 2
    elif [[ "$1" == /mnt/* && -e "$1" ]]; then
      args+=("$(wslpath -w "$1")"); shift   # build context or file path
    else
      args+=("$1"); shift
    fi
  done
  printf '%s\n' "${args[@]}"
}

if [ "$1" = "--self-test" ]; then
  fail() { echo "FAIL: $1"; echo "fix: $2"; exit 1; }
  command -v wslpath >/dev/null || fail "wslpath not found, this is not WSL" "run this inside WSL"
  [ -x "$DOCKER_EXE" ] || fail "docker.exe not found at $DOCKER_EXE" "install Docker Desktop or set DOCKER_EXE"
  "$DOCKER_EXE" info >/dev/null 2>&1 || fail "the Docker daemon is not running" "start Docker Desktop and wait for it"
  got=$(translate -v /mnt/c/Windows:/data:ro | tail -1)
  [ "$got" = 'C:\Windows:/data:ro' ] || fail "path translation gave '$got'" "check wslpath -w /mnt/c/Windows"
  echo "PASS: docker.exe reachable, daemon up, -v translation works"
  exit 0
fi

mapfile -t translated < <(translate "$@")
exec "$DOCKER_EXE" "${translated[@]}"
