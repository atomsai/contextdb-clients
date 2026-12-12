/**
 * Typed contracts for the data-plane API, mirroring openapi/v1alpha.yaml.
 * Keep these in sync with the contract in the same PR that changes either.
 */

export type EpistemicSource = "user_stated" | "agent_inferred" | "third_party";
export type PortableImportFormat =
  | "auto"
  | "cmf_v1"
  | "chatgpt"
  | "claude"
  | "mem0"
  | "markdown";
export type PortableDetectedFormat =
  | "cmf_v1"
  | "chatgpt"
  | "claude"
  | "mem0"
  | "markdown";
export type PortableExportFormat = "cmf_v1" | "markdown";
export type EvolutionOperation = "add" | "update" | "delete" | "noop";
export type EvolutionOutcome =
  | "added"
  | "updated"
  | "deleted"
  | "noop"
  | "contested";

export interface ConsistencyToken {
  memory_version: number;
  primary_wal_lsn: string | null;
}

export interface Memory {
  id: string;
  content: string;
  user_id: string | null;
  epistemic_source: EpistemicSource;
  confidence: number;
  corroboration_count: number;
  action_relevant: boolean;
  requires_confirmation: boolean;
  confirmed: boolean;
  independent_corroboration: number;
  injection_suspect: boolean;
  entity_key: string | null;
  attribute_key: string | null;
  valid_until: string | null;
  superseded_by: string | null;
  memory_version?: number;
  primary_wal_lsn?: string | null;
  expires_at?: string | null;
}

export interface EvolutionResult extends ConsistencyToken {
  requested_operation: EvolutionOperation;
  applied_operation: EvolutionOperation;
  outcome: EvolutionOutcome;
  memory: Memory | null;
  previous_memory_ids: string[];
  deleted_memory_ids: string[];
  noop_reason: string | null;
  request_id: string;
}

export interface RecallResult {
  context: string;
  memories: Memory[];
}

export type ReadConsistency = "default" | "primary" | "replica_fallback";

export type ActionOutcome = "act" | "ask" | "abstain";

export interface ActionDecision {
  decision_id: string;
  outcome: ActionOutcome;
  memories: Memory[];
  pending_confirmation_ids: string[];
  slot_scoped?: boolean;
  slot_unscoped?: boolean;
  warning?: string;
}

export interface WorkingItem {
  id: string;
  user_id: string | null;
  session_id: string;
  content: string;
  block_key: string | null;
  pinned: boolean;
  source?: EpistemicSource;
  metadata: Record<string, unknown>;
  injection_suspect: boolean;
  created_at: string;
}

export interface WorkingPushResult extends ConsistencyToken {
  item: WorkingItem;
  evicted_ids: string[];
  token_count: number;
  budget_utilization: number;
  memory_pressure: boolean;
  eviction_candidates: string[];
}

export interface WorkingReplaceResult extends ConsistencyToken {
  item: WorkingItem;
  replaced_id: string | null;
  token_count: number;
  budget_utilization: number;
  memory_pressure: boolean;
  eviction_candidates: string[];
}

export interface WorkingListResult {
  session_id: string;
  context: string;
  items: WorkingItem[];
  token_count: number;
  budget_utilization: number;
  memory_pressure: boolean;
  eviction_candidates: string[];
}

export interface WorkingClearResult extends ConsistencyToken {
  session_id: string;
  deleted: number;
}

export interface EntityRelation {
  id: string;
  user_id: string | null;
  subject_entity: string;
  relation: string;
  object_entity: string;
  content: string;
  source: EpistemicSource;
  confidence: number;
  valid_from: string | null;
  valid_to: string | null;
  superseded_by: string | null;
  created_at: string;
}

export interface RelationUpsertResult extends ConsistencyToken {
  relation: EntityRelation;
  superseded_ids: string[];
}

export interface ExperienceItem {
  id: string;
  user_id: string | null;
  kind: "trajectory" | "reflection";
  content: string;
  action: string | null;
  outcome: string | null;
  success: boolean | null;
  reflection_on: string | null;
  session_id: string | null;
  context: Record<string, unknown>;
  injection_suspect: boolean;
  event_time: string | null;
  created_at: string;
  memory_version?: number;
  primary_wal_lsn?: string | null;
}

export interface TimelineEvent extends Memory {
  memory_type: "factual" | "experiential" | "working";
  session_id: string | null;
  event_time: string | null;
  created_at: string;
}

export interface MemoriesImportPreviewItem {
  content: string;
  epistemic_source: EpistemicSource;
  confidence: number;
  entity: string | null;
  attribute: string | null;
  action_relevant: boolean | null;
  confirmed: boolean;
  expires_at: string | null;
}

export interface MemoriesImportResponse {
  format_detected: PortableDetectedFormat;
  imported: number;
  skipped: number;
  dry_run: boolean;
  memory_ids: string[];
  items_preview: MemoriesImportPreviewItem[];
  memory_version?: number;
  primary_wal_lsn?: string | null;
}

export interface CmfV1Record {
  schema: "cmf/v1";
  kind: "factual" | "working" | "relation";
  id: string;
  content: string;
  epistemic_source: string;
  confidence: number;
  entity: string | null;
  attribute: string | null;
  action_relevant: boolean;
  confirmed: boolean;
  created_at: string;
  expires_at: string | null;
  session_id?: string;
  block_key?: string | null;
  pinned?: boolean;
  subject_entity?: string;
  relation?: string;
  object_entity?: string;
}

export interface MemoriesExportResponse {
  schema: "cmf/v1";
  format: PortableExportFormat;
  user_id: string;
  exported_at: string;
  count: number;
  counts: {
    factual: number;
    working: number;
    relations: number;
  };
  jsonl?: string;
  records?: CmfV1Record[];
  markdown?: string;
}

export interface ContextPack {
  context: string;
  memories: Memory[];
  working_memories: WorkingItem[];
  pending_confirmations: Memory[];
  relations: EntityRelation[];
  experiential_memories: ExperienceItem[];
  counts: {
    factual: number;
    working: number;
    pending_confirmations: number;
    relations: number;
    experiential: number;
  };
  truncated: boolean;
  omitted_counts: Record<string, number>;
  memory_pressure: boolean;
  eviction_candidates: string[];
}

export type ReceiptStatus = "succeeded" | "failed" | "skipped";
export type PolicyAlignment = "aligned" | "violated";

export interface ExecutionReceipt {
  id: string;
  decision_id: string;
  action_name: string;
  status: ReceiptStatus;
  policy_alignment: PolicyAlignment;
  external_ref: string | null;
  error_code: string | null;
  request_id: string;
  created_at: string;
}

export interface ExecutionReceiptResponse {
  decision_id: string;
  outcome: ActionOutcome;
  receipt: ExecutionReceipt;
}

export type ForgetMode = "memory" | "slot" | "partition";

export interface ForgetResponse extends ConsistencyToken {
  mode: ForgetMode;
  deleted: number;
  verified: boolean | null;
  request_id: string;
}

export interface Health {
  ok: boolean;
  service: string;
  sdk_pin?: string;
}

export interface Ready {
  ready: boolean;
  checks: Record<string, boolean>;
}

export interface RememberItem {
  content: string;
  source?: EpistemicSource;
  confidence?: number;
  action_relevant?: boolean;
  entity?: string;
  attribute?: string;
}

export type FormationMode = "propose" | "commit";

export type FormationStatus =
  | "completed"
  | "no_memories"
  | "provider_unavailable"
  | "provider_error"
  | "invalid_output"
  | "timed_out"
  | "budget_exhausted"
  | "storage_error"
  | "internal_error"
  | "interrupted";

export interface FormationTurn {
  speaker: "user" | "agent" | "third_party";
  content: string;
}

export interface FormationCandidate {
  content: string | null;
  quote: string | null;
  turn_indexes: number[];
  source: EpistemicSource;
  confidence: number;
  action_relevant: boolean;
  entity: string | null;
  attribute: string | null;
  operation: EvolutionOperation;
  target_memory_id: string | null;
  noop_reason: string | null;
  /** Null only when parsing a pre-evolution v1 implicit-ADD response. */
  candidate_key: string | null;
}

export interface FormationOperationResult {
  candidate_key: string;
  requested_operation: EvolutionOperation;
  applied_operation: EvolutionOperation;
  outcome: EvolutionOutcome;
  memory_id: string | null;
  previous_memory_ids: string[];
  deleted_memory_ids: string[];
  target_memory_id: string | null;
  noop_reason: string | null;
}

export type FormationOperationCounts = Record<
  "added" | "updated" | "deleted" | "noop",
  number
>;

export interface FormationResponse {
  run_id: string;
  status: FormationStatus;
  mode: FormationMode;
  attempts: number;
  candidates: FormationCandidate[];
  memories: Memory[];
  memory_ids: string[];
  operation_results: FormationOperationResult[];
  /** Empty only when parsing a pre-evolution v1 response. */
  operation_counts: Partial<FormationOperationCounts>;
  memory_version: number | null;
  primary_wal_lsn: string | null;
  error_code: string | null;
  request_id: string;
}

export type FormationJobStatus =
  | "queued"
  | "running"
  | "retry_wait"
  | "succeeded"
  | "failed";

export type FormationTerminalReason =
  | "completed"
  | "no_memories"
  | "input_rejected"
  | "pii_rejected"
  | "scope_rejected"
  | "result_rejected"
  | "provider_unavailable"
  | "provider_error"
  | "deadline_exceeded"
  | "max_attempts"
  | "worker_lost"
  | "commit_rejected"
  | "storage_error"
  | "internal_error"
  | "configuration_changed";

export interface FormationJobSubmission {
  job_id: string;
  status: FormationJobStatus;
  request_id: string;
}

export interface FormationCandidateReview {
  content: string | null;
  quote: string | null;
  turn_indexes: number[];
  source: EpistemicSource | null;
  confidence: number | null;
  action_relevant: boolean | null;
  entity: string | null;
  attribute: string | null;
  operation: EvolutionOperation | null;
  target_memory_id: string | null;
  noop_reason: string | null;
  candidate_key: string | null;
  accepted: boolean;
  candidate_index?: number;
  rejection_reason: string | null;
}

export interface FormationJobAttempt {
  attempt: number;
  status:
    | "running"
    | "succeeded"
    | "retry"
    | "failed"
    | "worker_lost"
    | "deadline_exceeded";
  provider_called: boolean;
  provider: string;
  model: string;
  latency_ms: number;
  accepted_count: number;
  rejected_count: number;
  provider_cost_usd: number | null;
  error_code: string | null;
  failure_reason: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface FormationJobResult {
  mode: FormationMode;
  terminal_reason: FormationTerminalReason;
  candidates: FormationCandidateReview[];
  memory_ids: string[];
  operation_results: FormationOperationResult[];
  /** Empty only when parsing a pre-evolution v1 result. */
  operation_counts: Partial<FormationOperationCounts>;
  memory_version: number | null;
  primary_wal_lsn: string | null;
  accepted_count: number;
  rejected_count: number;
  provider: string;
  model: string;
  turns: number;
  provider_attempts: number;
  provider_latency_ms: number;
  provider_cost_usd: number | null;
  error_code: string | null;
}

export interface FormationJob extends FormationJobSubmission {
  mode: FormationMode;
  attempt_count: number;
  provider_attempts: number;
  max_attempts: number;
  max_provider_attempts: number;
  terminal_reason: FormationTerminalReason | null;
  error_code: string | null;
  accepted_count: number;
  rejected_count: number;
  provider: string;
  model: string;
  provider_latency_ms: number;
  provider_cost_usd: number | null;
  elapsed_ms: number;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  attempts: FormationJobAttempt[];
  result: FormationJobResult | null;
}

const epistemicSources = [
  "user_stated",
  "agent_inferred",
  "third_party",
] as const;
const evolutionOperations = ["add", "update", "delete", "noop"] as const;
const evolutionOutcomes = [
  "added",
  "updated",
  "deleted",
  "noop",
  "contested",
] as const;
const formationModes = ["propose", "commit"] as const;
const formationStatuses = [
  "completed",
  "no_memories",
  "provider_unavailable",
  "provider_error",
  "invalid_output",
  "timed_out",
  "budget_exhausted",
  "storage_error",
  "internal_error",
  "interrupted",
] as const;
const formationJobStatuses = [
  "queued",
  "running",
  "retry_wait",
  "succeeded",
  "failed",
] as const;
const formationTerminalReasons = [
  "completed",
  "no_memories",
  "input_rejected",
  "pii_rejected",
  "scope_rejected",
  "result_rejected",
  "provider_unavailable",
  "provider_error",
  "deadline_exceeded",
  "max_attempts",
  "worker_lost",
  "commit_rejected",
  "storage_error",
  "internal_error",
  "configuration_changed",
] as const;
const formationAttemptStatuses = [
  "running",
  "succeeded",
  "retry",
  "failed",
  "worker_lost",
  "deadline_exceeded",
] as const;
const operationCountKeys = ["added", "updated", "deleted", "noop"] as const;
const candidateKeyPattern = /^fmc_[a-f0-9]{40}$/;
const operationResultKeyPattern =
  /^(?:fmc_[a-f0-9]{40}|legacy_v1_[0-9]+)$/;
const formationJobIdPattern = /^frm_[a-f0-9]{32}$/;
const primaryWalLsnPattern = /^[0-9A-F]+\/[0-9A-F]+$/;
const formationPrimaryWalLsnPattern = /^[0-9A-Fa-f]+\/[0-9A-Fa-f]+$/;

function objectValue(value: unknown, name: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new Error(`${name} must be an object`);
  }
  return value as Record<string, unknown>;
}

function arrayValue(value: unknown, name: string, maxItems?: number): unknown[] {
  if (!Array.isArray(value) || (maxItems !== undefined && value.length > maxItems)) {
    throw new Error(
      `${name} must be an array${maxItems === undefined ? "" : ` with at most ${maxItems} items`}`,
    );
  }
  return value;
}

function stringValue(
  value: unknown,
  name: string,
  options: {
    allowEmpty?: boolean;
    maxLength?: number;
    pattern?: RegExp;
  } = {},
): string {
  if (
    typeof value !== "string" ||
    (!options.allowEmpty && value.length === 0) ||
    (options.maxLength !== undefined && value.length > options.maxLength) ||
    (options.pattern !== undefined && !options.pattern.test(value))
  ) {
    throw new Error(`${name} has an invalid string value`);
  }
  return value;
}

function nullableString(
  value: unknown,
  name: string,
  options: {
    allowEmpty?: boolean;
    maxLength?: number;
    pattern?: RegExp;
  } = {},
): string | null {
  if (value === null) return null;
  return stringValue(value, name, options);
}

function enumValue<const T extends readonly string[]>(
  value: unknown,
  name: string,
  allowed: T,
): T[number] {
  if (typeof value !== "string" || !allowed.includes(value)) {
    throw new Error(`${name} must be one of: ${allowed.join(", ")}`);
  }
  return value as T[number];
}

function booleanValue(value: unknown, name: string): boolean {
  if (typeof value !== "boolean") throw new Error(`${name} must be a boolean`);
  return value;
}

function integerValue(
  value: unknown,
  name: string,
  options: { minimum?: number; maximum?: number } = {},
): number {
  if (
    typeof value !== "number" ||
    !Number.isInteger(value) ||
    (options.minimum !== undefined && value < options.minimum) ||
    (options.maximum !== undefined && value > options.maximum)
  ) {
    throw new Error(`${name} is outside its integer bounds`);
  }
  return value;
}

function numberValue(
  value: unknown,
  name: string,
  options: { minimum?: number; maximum?: number } = {},
): number {
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    (options.minimum !== undefined && value < options.minimum) ||
    (options.maximum !== undefined && value > options.maximum)
  ) {
    throw new Error(`${name} is outside its numeric bounds`);
  }
  return value;
}

function nullableNumber(
  value: unknown,
  name: string,
  options: { minimum?: number; maximum?: number } = {},
): number | null {
  return value === null ? null : numberValue(value, name, options);
}

function nullableInteger(
  value: unknown,
  name: string,
  options: { minimum?: number; maximum?: number } = {},
): number | null {
  return value === null ? null : integerValue(value, name, options);
}

function nullableWalLsn(
  value: unknown,
  name: string,
  pattern: RegExp = primaryWalLsnPattern,
): string | null {
  return nullableString(value, name, { pattern });
}

function stringArray(
  value: unknown,
  name: string,
  maxItems: number,
): string[] {
  return arrayValue(value, name, maxItems).map((item, index) =>
    stringValue(item, `${name}[${index}]`, { maxLength: 256 }),
  );
}

function hasOwn(value: Record<string, unknown>, key: string): boolean {
  return Object.prototype.hasOwnProperty.call(value, key);
}

function memoryValue(value: unknown, name: string): Memory {
  const memory = objectValue(value, name);
  stringValue(memory.id, `${name}.id`, { maxLength: 256 });
  return memory as unknown as Memory;
}

function operationCounts(
  value: unknown,
  name: string,
): FormationOperationCounts {
  const counts = objectValue(value, name);
  if (
    Object.keys(counts).length !== operationCountKeys.length ||
    !operationCountKeys.every((key) => hasOwn(counts, key))
  ) {
    throw new Error(
      `${name} must contain exactly added, updated, deleted, and noop`,
    );
  }
  return {
    added: integerValue(counts.added, `${name}.added`, {
      minimum: 0,
      maximum: 20,
    }),
    updated: integerValue(counts.updated, `${name}.updated`, {
      minimum: 0,
      maximum: 20,
    }),
    deleted: integerValue(counts.deleted, `${name}.deleted`, {
      minimum: 0,
      maximum: 20,
    }),
    noop: integerValue(counts.noop, `${name}.noop`, {
      minimum: 0,
      maximum: 20,
    }),
  };
}

function parseFormationCandidate(value: unknown): FormationCandidate {
  const candidate = objectValue(value, "candidate");
  const operation = hasOwn(candidate, "operation")
    ? enumValue(candidate.operation, "candidate.operation", evolutionOperations)
    : "add";
  return {
    content: nullableString(candidate.content, "candidate.content", {
      allowEmpty: true,
    }),
    quote: nullableString(candidate.quote, "candidate.quote", {
      allowEmpty: true,
    }),
    turn_indexes: arrayValue(
      candidate.turn_indexes,
      "candidate.turn_indexes",
    ).map((index, position) =>
      integerValue(index, `candidate.turn_indexes[${position}]`, { minimum: 0 }),
    ),
    source: enumValue(
      candidate.source,
      "candidate.source",
      epistemicSources,
    ),
    confidence: numberValue(candidate.confidence, "candidate.confidence", {
      minimum: 0,
      maximum: 1,
    }),
    action_relevant: booleanValue(
      candidate.action_relevant,
      "candidate.action_relevant",
    ),
    entity: nullableString(candidate.entity, "candidate.entity", {
      allowEmpty: true,
    }),
    attribute: nullableString(candidate.attribute, "candidate.attribute", {
      allowEmpty: true,
    }),
    operation,
    target_memory_id: hasOwn(candidate, "target_memory_id")
      ? nullableString(candidate.target_memory_id, "candidate.target_memory_id", {
          maxLength: 256,
        })
      : null,
    noop_reason: hasOwn(candidate, "noop_reason")
      ? nullableString(candidate.noop_reason, "candidate.noop_reason", {
          allowEmpty: true,
          maxLength: 64,
        })
      : null,
    candidate_key: hasOwn(candidate, "candidate_key")
      ? stringValue(candidate.candidate_key, "candidate.candidate_key", {
          pattern: candidateKeyPattern,
        })
      : null,
  };
}

function parseFormationOperationResult(
  value: unknown,
): FormationOperationResult {
  const result = objectValue(value, "operation_result");
  return {
    candidate_key: stringValue(
      result.candidate_key,
      "operation_result.candidate_key",
      { pattern: operationResultKeyPattern },
    ),
    requested_operation: enumValue(
      result.requested_operation,
      "operation_result.requested_operation",
      evolutionOperations,
    ),
    applied_operation: enumValue(
      result.applied_operation,
      "operation_result.applied_operation",
      evolutionOperations,
    ),
    outcome: enumValue(
      result.outcome,
      "operation_result.outcome",
      evolutionOutcomes,
    ),
    memory_id: nullableString(
      result.memory_id,
      "operation_result.memory_id",
      { maxLength: 256 },
    ),
    previous_memory_ids: stringArray(
      result.previous_memory_ids,
      "operation_result.previous_memory_ids",
      100,
    ),
    deleted_memory_ids: stringArray(
      result.deleted_memory_ids,
      "operation_result.deleted_memory_ids",
      100,
    ),
    target_memory_id: nullableString(
      result.target_memory_id,
      "operation_result.target_memory_id",
      { maxLength: 256 },
    ),
    noop_reason: nullableString(
      result.noop_reason,
      "operation_result.noop_reason",
      { allowEmpty: true, maxLength: 256 },
    ),
  };
}

export function parseEvolutionResult(value: unknown): EvolutionResult {
  const result = objectValue(value, "evolution result");
  const memoryVersion = integerValue(
    result.memory_version,
    "memory_version",
    { minimum: 0 },
  );
  const primaryWalLsn = nullableWalLsn(
    result.primary_wal_lsn,
    "primary_wal_lsn",
  );
  let memory: Memory | null = null;
  if (result.memory !== null) {
    memory = {
      ...memoryValue(result.memory, "memory"),
      memory_version: memoryVersion,
      primary_wal_lsn: primaryWalLsn,
    };
  }
  return {
    requested_operation: enumValue(
      result.requested_operation,
      "requested_operation",
      evolutionOperations,
    ),
    applied_operation: enumValue(
      result.applied_operation,
      "applied_operation",
      evolutionOperations,
    ),
    outcome: enumValue(result.outcome, "outcome", evolutionOutcomes),
    memory,
    previous_memory_ids: stringArray(
      result.previous_memory_ids,
      "previous_memory_ids",
      100,
    ),
    deleted_memory_ids: stringArray(
      result.deleted_memory_ids,
      "deleted_memory_ids",
      100,
    ),
    noop_reason: nullableString(result.noop_reason, "noop_reason", {
      maxLength: 256,
    }),
    memory_version: memoryVersion,
    primary_wal_lsn: primaryWalLsn,
    request_id: stringValue(result.request_id, "request_id"),
  };
}

export function parseFormationResponse(value: unknown): FormationResponse {
  const response = objectValue(value, "formation response");
  const envelopeFields = [
    "memory_ids",
    "operation_results",
    "operation_counts",
    "memory_version",
    "primary_wal_lsn",
  ] as const;
  const presentFields = envelopeFields.filter((field) => hasOwn(response, field));
  if (presentFields.length !== 0 && presentFields.length !== envelopeFields.length) {
    const missing = envelopeFields.filter((field) => !hasOwn(response, field));
    throw new Error(
      `formation evolution envelope is incomplete; missing ${missing.join(", ")}`,
    );
  }
  const hasEvolutionEnvelope = presentFields.length === envelopeFields.length;
  return {
    run_id: stringValue(response.run_id, "run_id"),
    status: enumValue(response.status, "status", formationStatuses),
    mode: enumValue(response.mode, "mode", formationModes),
    attempts: integerValue(response.attempts, "attempts", {
      minimum: 0,
      maximum: 3,
    }),
    candidates: arrayValue(response.candidates, "candidates").map(
      parseFormationCandidate,
    ),
    memories: arrayValue(response.memories, "memories").map((memory, index) =>
      memoryValue(memory, `memories[${index}]`),
    ),
    memory_ids: hasEvolutionEnvelope
      ? stringArray(response.memory_ids, "memory_ids", 20)
      : [],
    operation_results: hasEvolutionEnvelope
      ? arrayValue(response.operation_results, "operation_results", 20).map(
          parseFormationOperationResult,
        )
      : [],
    operation_counts: hasEvolutionEnvelope
      ? operationCounts(response.operation_counts, "operation_counts")
      : {},
    memory_version: hasEvolutionEnvelope
      ? nullableInteger(response.memory_version, "memory_version", { minimum: 0 })
      : null,
    primary_wal_lsn: hasEvolutionEnvelope
      ? nullableWalLsn(
          response.primary_wal_lsn,
          "primary_wal_lsn",
          formationPrimaryWalLsnPattern,
        )
      : null,
    error_code: nullableString(response.error_code, "error_code", {
      allowEmpty: true,
    }),
    request_id: stringValue(response.request_id, "request_id"),
  };
}

export function parseFormationJobSubmission(
  value: unknown,
): FormationJobSubmission {
  const submission = objectValue(value, "formation job submission");
  return {
    job_id: stringValue(submission.job_id, "job_id", {
      pattern: formationJobIdPattern,
    }),
    status: enumValue(
      submission.status,
      "status",
      formationJobStatuses,
    ),
    request_id: stringValue(submission.request_id, "request_id"),
  };
}

function parseFormationCandidateReview(
  value: unknown,
): FormationCandidateReview {
  const candidate = objectValue(value, "candidate review");
  const source =
    candidate.source === null
      ? null
      : enumValue(candidate.source, "candidate.source", epistemicSources);
  const operation = hasOwn(candidate, "operation")
    ? candidate.operation === null
      ? null
      : enumValue(
          candidate.operation,
          "candidate.operation",
          evolutionOperations,
        )
    : source === null
      ? null
      : "add";
  return {
    content: nullableString(candidate.content, "candidate.content", {
      allowEmpty: true,
    }),
    quote: nullableString(candidate.quote, "candidate.quote", {
      allowEmpty: true,
    }),
    turn_indexes: arrayValue(
      candidate.turn_indexes,
      "candidate.turn_indexes",
    ).map((index, position) =>
      integerValue(index, `candidate.turn_indexes[${position}]`, { minimum: 0 }),
    ),
    source,
    confidence:
      candidate.confidence === null
        ? null
        : numberValue(candidate.confidence, "candidate.confidence", {
            minimum: 0,
            maximum: 1,
          }),
    action_relevant:
      candidate.action_relevant === null
        ? null
        : booleanValue(candidate.action_relevant, "candidate.action_relevant"),
    entity: nullableString(candidate.entity, "candidate.entity", {
      allowEmpty: true,
    }),
    attribute: nullableString(candidate.attribute, "candidate.attribute", {
      allowEmpty: true,
    }),
    operation,
    target_memory_id: hasOwn(candidate, "target_memory_id")
      ? nullableString(candidate.target_memory_id, "candidate.target_memory_id", {
          maxLength: 256,
        })
      : null,
    noop_reason: hasOwn(candidate, "noop_reason")
      ? nullableString(candidate.noop_reason, "candidate.noop_reason", {
          allowEmpty: true,
          maxLength: 64,
        })
      : null,
    candidate_key: hasOwn(candidate, "candidate_key")
      ? nullableString(candidate.candidate_key, "candidate.candidate_key", {
          pattern: candidateKeyPattern,
        })
      : null,
    accepted: booleanValue(candidate.accepted, "candidate.accepted"),
    candidate_index:
      candidate.candidate_index === undefined
        ? undefined
        : integerValue(candidate.candidate_index, "candidate.candidate_index", {
            minimum: -1,
          }),
    rejection_reason: nullableString(
      candidate.rejection_reason,
      "candidate.rejection_reason",
      { allowEmpty: true },
    ),
  };
}

function parseFormationJobAttempt(value: unknown): FormationJobAttempt {
  const attempt = objectValue(value, "formation attempt");
  return {
    attempt: integerValue(attempt.attempt, "attempt", {
      minimum: 1,
      maximum: 4,
    }),
    status: enumValue(attempt.status, "attempt.status", formationAttemptStatuses),
    provider_called: booleanValue(
      attempt.provider_called,
      "attempt.provider_called",
    ),
    provider: stringValue(attempt.provider, "attempt.provider", {
      allowEmpty: true,
    }),
    model: stringValue(attempt.model, "attempt.model", { allowEmpty: true }),
    latency_ms: integerValue(attempt.latency_ms, "attempt.latency_ms", {
      minimum: 0,
    }),
    accepted_count: integerValue(
      attempt.accepted_count,
      "attempt.accepted_count",
      { minimum: 0, maximum: 20 },
    ),
    rejected_count: integerValue(
      attempt.rejected_count,
      "attempt.rejected_count",
      { minimum: 0, maximum: 40 },
    ),
    provider_cost_usd: nullableNumber(
      attempt.provider_cost_usd,
      "attempt.provider_cost_usd",
      { minimum: 0 },
    ),
    error_code: nullableString(attempt.error_code, "attempt.error_code", {
      allowEmpty: true,
    }),
    failure_reason: nullableString(
      attempt.failure_reason,
      "attempt.failure_reason",
      { allowEmpty: true },
    ),
    started_at: stringValue(attempt.started_at, "attempt.started_at"),
    finished_at: nullableString(
      attempt.finished_at,
      "attempt.finished_at",
      { allowEmpty: true },
    ),
  };
}

function parseFormationJobResult(value: unknown): FormationJobResult {
  const result = objectValue(value, "formation job result");
  const resultFields = ["operation_results", "operation_counts"] as const;
  const presentFields = resultFields.filter((field) => hasOwn(result, field));
  if (presentFields.length !== 0 && presentFields.length !== resultFields.length) {
    const missing = resultFields.filter((field) => !hasOwn(result, field));
    throw new Error(
      `formation operation result is incomplete; missing ${missing.join(", ")}`,
    );
  }
  const hasOperationResults = presentFields.length === resultFields.length;
  return {
    mode: enumValue(result.mode, "result.mode", formationModes),
    terminal_reason: enumValue(
      result.terminal_reason,
      "result.terminal_reason",
      formationTerminalReasons,
    ),
    candidates: arrayValue(result.candidates, "result.candidates", 60).map(
      parseFormationCandidateReview,
    ),
    memory_ids: stringArray(result.memory_ids, "result.memory_ids", 20),
    operation_results: hasOperationResults
      ? arrayValue(result.operation_results, "result.operation_results", 20).map(
          parseFormationOperationResult,
        )
      : [],
    operation_counts: hasOperationResults
      ? operationCounts(result.operation_counts, "result.operation_counts")
      : {},
    memory_version: nullableInteger(
      result.memory_version,
      "result.memory_version",
      { minimum: 0 },
    ),
    primary_wal_lsn: nullableWalLsn(
      result.primary_wal_lsn,
      "result.primary_wal_lsn",
      formationPrimaryWalLsnPattern,
    ),
    accepted_count: integerValue(
      result.accepted_count,
      "result.accepted_count",
      { minimum: 0, maximum: 20 },
    ),
    rejected_count: integerValue(
      result.rejected_count,
      "result.rejected_count",
      { minimum: 0, maximum: 40 },
    ),
    provider: stringValue(result.provider, "result.provider", {
      allowEmpty: true,
    }),
    model: stringValue(result.model, "result.model", { allowEmpty: true }),
    turns: integerValue(result.turns, "result.turns", {
      minimum: 1,
      maximum: 100,
    }),
    provider_attempts: integerValue(
      result.provider_attempts,
      "result.provider_attempts",
      { minimum: 0, maximum: 3 },
    ),
    provider_latency_ms: integerValue(
      result.provider_latency_ms,
      "result.provider_latency_ms",
      { minimum: 0 },
    ),
    provider_cost_usd: nullableNumber(
      result.provider_cost_usd,
      "result.provider_cost_usd",
      { minimum: 0 },
    ),
    error_code: nullableString(result.error_code, "result.error_code", {
      allowEmpty: true,
    }),
  };
}

export function parseFormationJob(value: unknown): FormationJob {
  const job = objectValue(value, "formation job");
  const result =
    job.result === null ? null : parseFormationJobResult(job.result);
  return {
    job_id: stringValue(job.job_id, "job_id", {
      pattern: formationJobIdPattern,
    }),
    status: enumValue(job.status, "status", formationJobStatuses),
    mode: enumValue(job.mode, "mode", formationModes),
    attempt_count: integerValue(job.attempt_count, "attempt_count", {
      minimum: 0,
      maximum: 4,
    }),
    provider_attempts: integerValue(
      job.provider_attempts,
      "provider_attempts",
      { minimum: 0, maximum: 3 },
    ),
    max_attempts: integerValue(job.max_attempts, "max_attempts", {
      minimum: 1,
      maximum: 4,
    }),
    max_provider_attempts: integerValue(
      job.max_provider_attempts,
      "max_provider_attempts",
      { minimum: 1, maximum: 3 },
    ),
    terminal_reason:
      job.terminal_reason === null
        ? null
        : enumValue(
            job.terminal_reason,
            "terminal_reason",
            formationTerminalReasons,
          ),
    error_code: nullableString(job.error_code, "error_code", {
      allowEmpty: true,
    }),
    accepted_count: integerValue(job.accepted_count, "accepted_count", {
      minimum: 0,
      maximum: 20,
    }),
    rejected_count: integerValue(job.rejected_count, "rejected_count", {
      minimum: 0,
      maximum: 40,
    }),
    provider: stringValue(job.provider, "provider", { allowEmpty: true }),
    model: stringValue(job.model, "model", { allowEmpty: true }),
    provider_latency_ms: integerValue(
      job.provider_latency_ms,
      "provider_latency_ms",
      { minimum: 0 },
    ),
    provider_cost_usd: nullableNumber(
      job.provider_cost_usd,
      "provider_cost_usd",
      { minimum: 0 },
    ),
    elapsed_ms: integerValue(job.elapsed_ms, "elapsed_ms", { minimum: 0 }),
    created_at: stringValue(job.created_at, "created_at"),
    started_at: nullableString(job.started_at, "started_at", {
      allowEmpty: true,
    }),
    completed_at: nullableString(job.completed_at, "completed_at", {
      allowEmpty: true,
    }),
    attempts: arrayValue(job.attempts, "attempts", 4).map(
      parseFormationJobAttempt,
    ),
    result,
    request_id: stringValue(job.request_id, "request_id"),
  };
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public requestId?: string,
  ) {
    super(`[${status}] ${code}: ${message}`);
    this.name = "ApiError";
  }
}
