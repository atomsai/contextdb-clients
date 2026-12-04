# ContextDB Cloud SDKs for AI agent memory

Add persistent, action-aware memory to Python and TypeScript AI agents through
the hosted ContextDB API. These public clients cover explicit ADD, UPDATE,
DELETE, and NOOP memory evolution; recall; read-your-writes consistency; action
decisions; confirmations; execution receipts; verifiable deletion; and durable
asynchronous memory formation.

The repository contains transport clients, strict OpenAPI contracts, the
Memory CI CLI, starter kits, tests, and docs. The multi-tenant server, managed
sources, operations, billing, and enterprise control plane remain private.

The binding placement rule is documented in
[PUBLIC_BOUNDARY.md](PUBLIC_BOUNDARY.md) and checked in CI.

## Memory Evolution

Use `evolve` when a fact changes, is retracted, or is already known. Every call
requires a caller-chosen `Idempotency-Key` so a retry cannot apply the same
logical change twice.

```python
corrected = await db.evolve(
    "caller-1",
    "update",
    idempotency_key="call-456-correction-v1",
    target_memory_id=current_memory_id,
    content="My preferred visit day is Sunday.",
    source="user_stated",
)
```

- **Correction:** use `update` with a target memory ID or an
  `entity`/`attribute` slot. The result exposes the replacement and previous
  memory IDs.
- **Retraction:** use `delete` with a target or slot. The result exposes every
  deleted memory ID.
- **Duplicate or no durable change:** use `noop` with a short reason such as
  `duplicate`. The operation is audited without inventing a write.

The response reports requested and applied operations, outcome, optional
memory, lineage/deleted IDs, NOOP reason, memory version, primary WAL position,
and request ID. Formation responses expose the same operation evidence plus a
server-derived candidate key and per-operation counts.

## Memory CI

Run a hosted memory evaluation suite in CI and fail the job when behavior
regresses.

Memory CI is **Hosted Alpha**. The public package is `0.1.0a1`, the reusable
Action tag is `0.1.0`, and there is no availability SLA.

For GitHub Actions, prefer the reusable Action:

```yaml
- name: Run ContextDB Memory CI
  uses: atomsai/contextdb-clients@memory-ci-action-v0.1.0
  with:
    token: ${{ secrets.CONTEXTDB_EVAL_TOKEN }}
    project-id: ${{ vars.CONTEXTDB_PROJECT_ID }}
    suite-id: ${{ vars.CONTEXTDB_EVAL_SUITE_ID }}
    upload-artifacts: "true"
```

It sets up Python 3.12, installs the pinned public CLI, adds a safe job summary,
and uploads content-free JSON and JUnit exports after the run. See the
[Action guide](memory-ci/action/README.md) and
[complete workflow](memory-ci/action/examples/github-actions.yml).

For other CI systems or a direct shell step, use the raw CLI:

```bash
pip install contextdb-memory-ci==0.1.0a1

contextdb-memory-ci run \
  --project-id "$CONTEXTDB_PROJECT_ID" \
  --suite-id "$CONTEXTDB_EVAL_SUITE_ID" \
  --json-output memory-ci.json \
  --junit-output memory-ci.xml
```

Set `CONTEXTDB_EVAL_TOKEN` to a `cbe_` evaluation token stored as a CI secret.
The CLI starts one run, polls until terminal, and then writes requested safe
exports atomically. Omit `--baseline-run-id` to use the suite's pinned
baseline. A passed run with no baseline exits `2` unless
`--allow-no-baseline` is set.

Configuration can come from command options or these environment variables:

- `CONTEXTDB_EVAL_TOKEN`: required `cbe_` evaluation token
- `CONTEXTDB_PROJECT_ID`: required project ID
- `CONTEXTDB_EVAL_SUITE_ID`: required suite ID
- `CONTEXTDB_EVALS_BASE_URL`: optional API base URL
- `CONTEXTDB_EVAL_IDEMPOTENCY_KEY`: optional stable retry key

When no idempotency key is supplied, GitHub run ID, run attempt, and suite ID
produce a stable key. Outside GitHub, the CLI prints a generated local key so
the same run can be retried safely.

Exit codes are intentionally small:

- `0`: passed and unchanged, or passed without a baseline when explicitly
  allowed
- `1`: failed behavior or a regression
- `2`: operational error, cancellation, timeout, malformed response, or no
  baseline by default

Safe status contains only opaque IDs, aggregate counts and progress, bounded
limits, timestamps, regression state, and a machine terminal reason. JSON and
JUnit exports are content-free. The CLI does not print tokens, case names,
queries, assertions, memory content, or raw failures. HTTP `5xx` responses are
operational failures, never behavioral regressions.

Run or export retention may be bounded. This repository contains the public
transport, schemas, CLI, Action, tests, and docs only. Hosted execution,
queueing, authentication, token issuance, and tenancy remain private.

Learn more at [contextdb.ai/evals](https://contextdb.ai/evals) and in the
[ContextDB documentation](https://contextdb.ai/docs).

## Python

```bash
pip install contextdb-cloud-client==0.3.0a1
```

```python
from contextdb_cloud_client import CloudClient

async with CloudClient(
    "https://api.contextdb.ai",
    api_key="cdb_...",
) as db:
    saved = await db.remember(
        "caller-1",
        "Thursday works",
        source="user_stated",
    )
    recalled = await db.recall(
        "caller-1",
        "When can they come in?",
        min_memory_version=saved.memory_version,
    )
```

## TypeScript

```bash
npm install @contextdb/cloud@0.3.0-alpha.1
```

```ts
import { CloudClient } from "@contextdb/cloud";

const db = new CloudClient({
  baseUrl: "https://api.contextdb.ai",
  apiKey: process.env.CONTEXTDB_API_KEY!,
});

const duplicate = await db.evolve("caller-1", "noop", {
  idempotencyKey: "call-456-duplicate-v1",
  noopReason: "duplicate",
});
```

Project API keys are server credentials. Never place them in browser code.

## Asynchronous memory formation

Submit structured conversation turns after an interaction, then poll one
durable job without blocking the realtime agent:

```python
submitted = await db.submit_formation_job(
    "caller-1",
    [{"speaker": "user", "content": "I prefer Saturday mornings."}],
    mode="propose",
    idempotency_key="call-456-formation-v1",
)
job = await db.get_formation_job(submitted.job_id)
```

Formation is Hosted Alpha. It accepts structured text turns only and does not
claim audio ingestion, cancellation, job listing, or an availability SLO.
Synchronous and asynchronous v1 responses carry operation candidates, opaque
targets, server-derived candidate keys, operation results/counts, deleted IDs,
and consistency tokens. Legacy v1 candidates without an operation remain
implicit ADD; clients do not fabricate missing operation results.

## Status and limitations

The public clients and hosted API are alpha. Formation accepts structured text
turns only; there is no audio upload, cancellation, job listing, retention API,
or public availability SLO. On August 24, 2026, a bounded hosted proof passed
direct ADD, UPDATE, NOOP, and DELETE; real-provider Formation UPDATE, NOOP, and
DELETE; consistency, lineage, Memory CI, privacy, and zero-residue cleanup.
That proves the functional path, not sustained load, failover, availability, or
an SLO. This repository contains contract and thin transport only, not the
hosted planner, worker, tenancy, commit ledger, or recovery implementation.

## Agent framework starter kits

Start from a working memory lifecycle instead of wiring one framework callback
at a time:

- [OpenAI Agents SDK memory starter](starters/openai-agents-python/)
- [LangGraph persistent memory starter](starters/langgraph-python/)
- [Vercel AI SDK memory starter](starters/vercel-ai-sdk/)
- [LiveKit Agents caller-memory starter](starters/livekit-agents-python/)
- [PyAI Omni voice-agent memory starter](starters/pyai-omni/)

Each starter recalls before the model answers, writes only selected durable
facts, keeps keys server-side, and shows where action evaluation belongs.
Browse the [starter-kit guide](starters/) for the shared contract and official
framework references.

## Contract

`openapi/v1alpha.yaml` is the strict memory data-plane contract consumed by
the Python and TypeScript clients. `openapi/evals-v1.yaml` is the separate
Memory CI contract. Server implementation code is intentionally absent.

## What can you build with ContextDB Cloud?

### Voice agents that remember caller preferences

Store appointment windows, language preferences, accessibility needs, and
confirmed constraints so callers do not repeat themselves on every call.

### Support agents that distinguish facts from wishes

Recall conversational context normally, then use action evaluation before
refunds, bookings, cancellations, or account changes.

### Workflow agents with an execution audit trail

Link the memory considered, act/ask/abstain decision, confirmation, and final
execution receipt under one durable decision ID.

### Read-after-write memory flows

Pass the returned `memory_version` and WAL position into recall when the next
turn must observe a newly written or deleted memory.

## Links

- [ContextDB Cloud documentation](https://contextdb.ai/docs)
- [Memory Evolution in ContextDB SDK 0.4.1](https://github.com/atomsai/contextdb/blob/v0.4.1/docs/memory_evolution.md)
- [ContextDB SDK 0.4.1 on PyPI](https://pypi.org/project/pycontextdb/0.4.1/)
- [Python package on PyPI](https://pypi.org/project/contextdb-cloud-client/)
- [TypeScript package on npm](https://www.npmjs.com/package/@contextdb/cloud)
- [ContextDB open-source engine](https://github.com/atomsai/contextdb)
- [Release notes](https://github.com/atomsai/contextdb-clients/releases)

## Frequently asked questions

### Is this the ContextDB server?

No. This repository contains public client libraries and API schemas. It does
not contain hosted service implementation code.

### Can I use ContextDB without Cloud?

Yes. Install the [Apache-2.0 `pycontextdb` engine](https://pypi.org/project/pycontextdb/)
for local or self-hosted memory.

### Can I put a ContextDB project key in browser code?

No. A `cdb_` key is a server credential. Keep it in a backend secret store.

### How do I correct or retract a memory?

Call `evolve(..., "update", ...)` for a correction and
`evolve(..., "delete", ...)` for a retraction. Supply either the opaque target
memory ID or an `entity`/`attribute` slot, plus a stable idempotency key.

### What should I send for a duplicate?

Send `noop` with `noop_reason="duplicate"` (Python) or
`noopReason: "duplicate"` (TypeScript). Do not turn a duplicate into another
ADD.

### Is ContextDB Cloud production-ready?

The clients and hosted service are alpha. The bounded hosted proof establishes
the functional path only. It does not establish sustained-load behavior,
failover, availability, or a public SLA.

## License

Apache-2.0. ContextDB trademarks are not licensed by Apache-2.0.
