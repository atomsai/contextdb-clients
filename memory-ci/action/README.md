# ContextDB Memory CI GitHub Action

Run a ContextDB Memory CI suite in a GitHub workflow and block behavioral
regressions without maintaining an install or polling step.

Memory CI is **Hosted Alpha**. The Action tag is `0.1.0`, it installs
`contextdb-memory-ci==0.1.0a1`, and there is no availability SLA.

## Usage

```yaml
- name: Run ContextDB Memory CI
  id: memory-ci
  uses: atomsai/contextdb-clients@memory-ci-action-v0.1.0
  with:
    token: ${{ secrets.CONTEXTDB_EVAL_TOKEN }}
    project-id: ${{ vars.CONTEXTDB_PROJECT_ID }}
    suite-id: ${{ vars.CONTEXTDB_EVAL_SUITE_ID }}
```

The Action sets up Python 3.12, installs the exact public CLI package, invokes
it, uploads its safe exports, and returns the CLI result. Evaluation remains a
hosted ContextDB service; the Action contains no service implementation.

Optional inputs:

- `baseline-run-id`: explicit baseline; omit it to use the suite's pinned
  baseline.
- `idempotency-key`: stable retry key; omit it to let the CLI derive one from
  the GitHub run.
- `timeout-seconds`: overall timeout, default `1800`.
- `poll-interval`: polling interval, default `2`.
- `allow-no-baseline`: opt into success without a baseline, default `false`.
- `upload-artifacts`: upload JSON and JUnit exports, default `true`.

The required inputs are `token`, `project-id`, and `suite-id`. The CLI performs
bounded validation of IDs, retry keys, timeouts, and polling intervals.

## Results and artifacts

The Action always requests a GitHub step summary plus content-free JSON and
JUnit exports under the runner's temporary directory. By default it uploads
both files with `actions/upload-artifact@v4` in an artifact named from the
GitHub run ID and attempt. Set `upload-artifacts: "false"` to skip the upload.
Missing exports are ignored so the final CLI result is still reported.

The Action exposes `exit-code`, `json-path`, and `junit-path` outputs. It waits
until after the upload step before returning the captured result:

- Exit `0`: the suite passed and was unchanged, or a no-baseline pass was
  explicitly allowed.
- Exit `1`: observed memory behavior failed or regressed.
- Exit `2`: the check could not determine behavior because of an operational
  error, cancellation, timeout, malformed response, or disallowed missing
  baseline.

Both `1` and `2` fail the workflow, but they mean different things: fix or
review behavior for `1`; investigate the evaluation operation for `2`.

## Secret handling

Pass an evaluation token from GitHub Secrets. The Action maps it only to
`CONTEXTDB_EVAL_TOKEN`; it is never added to command arguments, outputs,
artifact names, or summaries.

See the complete
[example workflow](examples/github-actions.yml). For non-GitHub CI, use the
[raw CLI](../python/README.md) directly.
