#!/usr/bin/env bash
set -euo pipefail

missing=0

check_command() {
  local name="$1"
  if ! command -v "$name" >/dev/null 2>&1; then
    echo "missing: $name"
    missing=1
    return
  fi
  echo "ok: $name"
}

check_command bash
check_command python3
check_command docker
check_command git

if command -v docker >/dev/null 2>&1; then
  if docker compose version >/dev/null 2>&1; then
    echo "ok: docker compose"
  else
    echo "missing: docker compose"
    missing=1
  fi

  if docker info >/dev/null 2>&1; then
    echo "ok: docker daemon"
  else
    echo "unavailable: docker daemon"
    missing=1
  fi
fi

exit "$missing"
