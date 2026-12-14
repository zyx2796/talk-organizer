#!/bin/sh
# The same entry point for images that have `sh` but no `bash`.
# $1 input dir, $2 output dir, $3 work dir (all optional).
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
exec python3 "$HERE/main.py" "${1:-/input}" "${2:-/app/output}" "${3:-/app/work}"
