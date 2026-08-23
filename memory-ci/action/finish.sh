#!/usr/bin/env bash
set -euo pipefail

case "${CONTEXTDB_ACTION_EXIT_CODE:-}" in
  0)
    exit 0
    ;;
  1)
    exit 1
    ;;
  2)
    exit 2
    ;;
  *)
    exit 2
    ;;
esac
