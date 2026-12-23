#!/usr/bin/env bash
# Production entry point. Tests and low-level CLI examples use run.sh directly.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
case "${1:-}" in
  selftest|lab) unset MIRACLE_OPERATOR;;
  *) export MIRACLE_OPERATOR=1;;
esac
exec bash "$here/run.sh" "$@"
