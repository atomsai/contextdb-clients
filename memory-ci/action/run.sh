#!/usr/bin/env bash
set -euo pipefail

output_dir="$(mktemp -d "${RUNNER_TEMP%/}/contextdb-memory-ci.XXXXXX")"
json_path="${output_dir}/result.json"
junit_path="${output_dir}/result.xml"

arguments=(
  run
  --project-id "${CONTEXTDB_ACTION_PROJECT_ID:-}"
  --suite-id "${CONTEXTDB_ACTION_SUITE_ID:-}"
  --timeout-seconds "${CONTEXTDB_ACTION_TIMEOUT_SECONDS:-}"
  --poll-interval "${CONTEXTDB_ACTION_POLL_INTERVAL:-}"
  --github-summary
  --json-output "${json_path}"
  --junit-output "${junit_path}"
)

if [[ -n "${CONTEXTDB_ACTION_BASELINE_RUN_ID:-}" ]]; then
  arguments+=(--baseline-run-id "${CONTEXTDB_ACTION_BASELINE_RUN_ID}")
fi

if [[ -n "${CONTEXTDB_ACTION_IDEMPOTENCY_KEY:-}" ]]; then
  arguments+=(--idempotency-key "${CONTEXTDB_ACTION_IDEMPOTENCY_KEY}")
fi

if [[ "${CONTEXTDB_ACTION_ALLOW_NO_BASELINE:-false}" == "true" ]]; then
  arguments+=(--allow-no-baseline)
fi

set +e
contextdb-memory-ci "${arguments[@]}"
raw_exit_code=$?
set -e

case "${raw_exit_code}" in
  0|1|2)
    exit_code="${raw_exit_code}"
    ;;
  *)
    exit_code="2"
    ;;
esac

printf 'exit-code=%s\njson-path=%s\njunit-path=%s\n' \
  "${exit_code}" "${json_path}" "${junit_path}" >> "${GITHUB_OUTPUT}"

exit 0
