#!/usr/bin/env bash
# Keep inputs, caches and generated media OUTSIDE the verified source tree.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
: "${MIRACLE_CACHE:=${XDG_CACHE_HOME:-${HOME:?}/.cache}/miracle-edit}"
export UV_PROJECT_ENVIRONMENT="${MIRACLE_CACHE}/env-$(python3 -I -B -S -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest()[:16])' "$here/uv.lock")"
case "$UV_PROJECT_ENVIRONMENT" in /*) ;; *) echo 'Use an absolute path for MIRACLE_CACHE' >&2; exit 2;; esac
case "$UV_PROJECT_ENVIRONMENT/" in "$here/"*) echo 'Keep MIRACLE_CACHE outside of the checkout' >&2; exit 2;; esac
for cmd in uv "${MIRACLE_FFMPEG:-ffmpeg}" "${MIRACLE_FFPROBE:-ffprobe}"; do
 command -v "$cmd" >/dev/null || { printf 'Missing: %s\n' "$cmd" >&2; exit 2; }
done
case "${1:-}" in
  lab) shift; script="$here/examples/studio_lab.py" ;;
  *) script="$here/miracle.py" ;;
esac
exec uv run --locked --project "$here" python -B -u "$script" "$@"
