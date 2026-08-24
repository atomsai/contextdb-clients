/**
 * CloudClient — the remote client for the ContextDB Cloud data plane.
 *
 * Speaks the versioned contract in openapi/v1alpha.yaml. The API
 * key is a project-wide server credential (`cdb_…`): keep it in your
 * server's secret store, never in a browser or client-side code.
 *
 * Hosted alpha. Not production-ready.
 */

import {
  ActionDecision,
  ApiError,
  ConsistencyToken,
  EpistemicSource,
  EvolutionOperation,
  EvolutionResult,
  ExecutionReceiptResponse,
  ForgetResponse,
  FormationJob,
  FormationJobSubmission,
  FormationMode,
  FormationResponse,
  FormationTurn,
  Health,
  Memory,
  Ready,
  ReadConsistency,
  RecallResult,
  ReceiptStatus,
  RememberItem,
  parseEvolutionResult,
  parseFormationJob,
  parseFormationJobSubmission,
  parseFormationResponse,
} from "./types.js";

export interface CloudClientOptions {
  baseUrl: string;
  apiKey: string;
  timeoutMs?: number;
  fetchFn?: typeof fetch;
}

export interface EvolveOptions {
  idempotencyKey: string;
  content?: string;
  source?: EpistemicSource;
  confidence?: number;
  actionRelevant?: boolean;
  entity?: string;
  attribute?: string;
  targetMemoryId?: string;
  metadata?: Record<string, unknown>;
  noopReason?: string;
  requestId?: string;
}

const userIdPattern = /^[A-Za-z0-9._:@+\-]{1,128}$/;
const idempotencyKeyPattern = /^[A-Za-z0-9._:\-]{8,128}$/;
const formationJobIdPattern = /^frm_[a-f0-9]{32}$/;
const metadataKeyPattern = /^[A-Za-z0-9._:\-]{1,128}$/;
const evolutionOperations = new Set(["add", "update", "delete", "noop"]);
const epistemicSources = new Set([
  "user_stated",
  "agent_inferred",
  "third_party",
]);
const formationModes = new Set(["propose", "commit"]);
const formationSpeakers = new Set(["user", "agent", "third_party"]);

function validateString(
  value: unknown,
  name: string,
  options: { pattern?: RegExp; maximum?: number } = {},
): asserts value is string {
  if (
    typeof value !== "string" ||
    value.trim().length === 0 ||
    (options.maximum !== undefined && value.length > options.maximum) ||
    (options.pattern !== undefined && !options.pattern.test(value))
  ) {
    throw new Error(`${name} has an invalid value`);
  }
}

function validateChoice(
  value: unknown,
  name: string,
  allowed: ReadonlySet<string>,
): void {
  if (typeof value !== "string" || !allowed.has(value)) {
    throw new Error(`${name} must be one of: ${[...allowed].join(", ")}`);
  }
}

function validateInteger(
  value: unknown,
  name: string,
  minimum: number,
  maximum: number,
): void {
  if (
    typeof value !== "number" ||
    !Number.isInteger(value) ||
    value < minimum ||
    value > maximum
  ) {
    throw new Error(`${name} must be between ${minimum} and ${maximum}`);
  }
}

function validateFormationInput(
  userId: string,
  turns: FormationTurn[],
  options: {
    mode?: FormationMode;
    sourceId?: string;
    maxMemories?: number;
  },
): void {
  validateString(userId, "userId", { pattern: userIdPattern });
  validateChoice(options.mode ?? "propose", "mode", formationModes);
  validateInteger(options.maxMemories ?? 10, "maxMemories", 1, 20);
  if (options.sourceId !== undefined) {
    validateString(options.sourceId, "sourceId", { pattern: userIdPattern });
  }
  if (!Array.isArray(turns) || turns.length < 1 || turns.length > 100) {
    throw new Error("turns must contain between 1 and 100 items");
  }
  turns.forEach((turn, index) => {
    if (
      typeof turn !== "object" ||
      turn === null ||
      Array.isArray(turn) ||
      Object.keys(turn).length !== 2 ||
      !Object.hasOwn(turn, "speaker") ||
      !Object.hasOwn(turn, "content")
    ) {
      throw new Error(
        `turns[${index}] must contain exactly speaker and content`,
      );
    }
    validateChoice(
      turn.speaker,
      `turns[${index}].speaker`,
      formationSpeakers,
    );
    validateString(turn.content, `turns[${index}].content`, { maximum: 2000 });
  });
}

function validateEvolveInput(
  userId: string,
  operation: EvolutionOperation,
  options: EvolveOptions,
): void {
  validateString(userId, "userId", { pattern: userIdPattern });
  validateChoice(operation, "operation", evolutionOperations);
  validateString(options.idempotencyKey, "idempotencyKey", {
    pattern: idempotencyKeyPattern,
  });
  if (options.content !== undefined) {
    validateString(options.content, "content", { maximum: 4000 });
  }
  if (options.source !== undefined) {
    validateChoice(options.source, "source", epistemicSources);
  }
  if (
    options.confidence !== undefined &&
    (typeof options.confidence !== "number" ||
      !Number.isFinite(options.confidence) ||
      options.confidence < 0 ||
      options.confidence > 1)
  ) {
    throw new Error("confidence must be between 0 and 1");
  }
  if (
    options.actionRelevant !== undefined &&
    typeof options.actionRelevant !== "boolean"
  ) {
    throw new Error("actionRelevant must be a boolean");
  }
  if (
    (options.entity === undefined) !== (options.attribute === undefined)
  ) {
    throw new Error("entity and attribute must be supplied together");
  }
  if (options.entity !== undefined) {
    validateString(options.entity, "entity", { maximum: 200 });
    validateString(options.attribute, "attribute", { maximum: 200 });
  }
  if (options.targetMemoryId !== undefined) {
    validateString(options.targetMemoryId, "targetMemoryId", { maximum: 256 });
  }
  if (options.noopReason !== undefined) {
    validateString(options.noopReason, "noopReason", { maximum: 256 });
  }
  if (options.metadata !== undefined) {
    if (
      typeof options.metadata !== "object" ||
      options.metadata === null ||
      Array.isArray(options.metadata) ||
      Object.keys(options.metadata).length > 50 ||
      Object.keys(options.metadata).some(
        (key) => !metadataKeyPattern.test(key),
      )
    ) {
      throw new Error("metadata exceeds its structured bounds");
    }
    let encoded: string;
    try {
      encoded = JSON.stringify(options.metadata);
    } catch {
      throw new Error("metadata must be JSON serializable");
    }
    if (new TextEncoder().encode(encoded).byteLength > 16_384) {
      throw new Error("metadata exceeds its structured bounds");
    }
  }

  const hasSlot =
    options.entity !== undefined && options.attribute !== undefined;
  if (operation === "add" || operation === "update") {
    if (options.content === undefined || options.source === undefined) {
      throw new Error(
        `${operation.toUpperCase()} requires content and source`,
      );
    }
    if (options.noopReason !== undefined) {
      throw new Error("noopReason is allowed only for NOOP");
    }
    if (operation === "add" && options.targetMemoryId !== undefined) {
      throw new Error("ADD does not accept targetMemoryId");
    }
    if (
      operation === "update" &&
      options.targetMemoryId === undefined &&
      !hasSlot
    ) {
      throw new Error("UPDATE requires targetMemoryId or entity+attribute");
    }
    return;
  }

  if (options.content !== undefined) {
    throw new Error(`${operation.toUpperCase()} does not accept content`);
  }
  if (
    options.source !== undefined ||
    options.confidence !== undefined ||
    options.actionRelevant !== undefined ||
    options.metadata !== undefined
  ) {
    throw new Error(
      `${operation.toUpperCase()} does not accept write attributes`,
    );
  }
  if (operation === "delete") {
    if (options.targetMemoryId === undefined && !hasSlot) {
      throw new Error("DELETE requires targetMemoryId or entity+attribute");
    }
    if (options.noopReason !== undefined) {
      throw new Error("noopReason is allowed only for NOOP");
    }
    return;
  }
  if (options.noopReason === undefined) {
    throw new Error("NOOP requires noopReason");
  }
}

export class CloudClient {
  private readonly baseUrl: string;
  private readonly apiKey: string;
  private readonly fetchFn: typeof fetch;

  constructor(options: CloudClientOptions) {
    if (typeof window !== "undefined") {
      throw new Error(
        "@contextdb/cloud is server-only; project API keys must never run in browser code",
      );
    }
    if (!options.apiKey.startsWith("cdb_")) {
      throw new Error("apiKey must be a project key (cdb_…)");
    }
    this.baseUrl = options.baseUrl.replace(/\/$/, "");
    this.apiKey = options.apiKey;
    this.fetchFn = options.fetchFn ?? fetch;
  }

  private async call<T>(
    method: string,
    path: string,
    body?: unknown,
    query?: Record<string, string>,
    requestId?: string,
    idempotencyKey?: string,
  ): Promise<T> {
    const url = new URL(this.baseUrl + path);
    for (const [k, v] of Object.entries(query ?? {})) url.searchParams.set(k, v);
    const headers: Record<string, string> = {
      authorization: `Bearer ${this.apiKey}`,
    };
    if (body !== undefined) headers["content-type"] = "application/json";
    if (requestId) headers["x-request-id"] = requestId;
    if (idempotencyKey) headers["idempotency-key"] = idempotencyKey;

    const resp = await this.fetchFn(url, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    let data: Record<string, unknown> = {};
    try {
      data = (await resp.json()) as Record<string, unknown>;
    } catch {
      throw new ApiError(resp.status, "non_json", "non-JSON response");
    }
    if (!resp.ok) {
      throw new ApiError(
        resp.status,
        String(data.code ?? "error"),
        String(data.message ?? `HTTP ${resp.status}`),
        data.request_id as string | undefined,
      );
    }
    return data as T;
  }

  async health(): Promise<Health> {
    return this.call<Health>("GET", "/health");
  }

  async ready(): Promise<Ready> {
    return this.call<Ready>("GET", "/ready");
  }

  async remember(
    userId: string,
    content: string,
    options: {
      source: EpistemicSource;
      confidence?: number;
      actionRelevant?: boolean;
      entity?: string;
      attribute?: string;
      requestId?: string;
      idempotencyKey?: string;
    },
  ): Promise<Memory> {
    const body: Record<string, unknown> = {
      user_id: userId,
      content,
      source: options.source,
    };
    if (options.confidence !== undefined) body.confidence = options.confidence;
    if (options.actionRelevant !== undefined)
      body.action_relevant = options.actionRelevant;
    if (options.entity !== undefined) body.entity = options.entity;
    if (options.attribute !== undefined) body.attribute = options.attribute;
    const data = await this.call<{ memory: Memory } & ConsistencyToken>(
      "POST",
      "/v1/remember",
      body,
      undefined,
      options.requestId,
      options.idempotencyKey,
    );
    return {
      ...data.memory,
      memory_version: data.memory_version,
      primary_wal_lsn: data.primary_wal_lsn,
    };
  }

  async rememberMany(
    userId: string,
    items: RememberItem[],
    requestId?: string,
    idempotencyKey?: string,
  ): Promise<Memory[]> {
    const data = await this.call<
      { memories: Memory[] } & ConsistencyToken
    >(
      "POST",
      "/v1/remember_many",
      { user_id: userId, items },
      undefined,
      requestId,
      idempotencyKey,
    );
    return data.memories.map((memory) => ({
      ...memory,
      memory_version: data.memory_version,
      primary_wal_lsn: data.primary_wal_lsn,
    }));
  }

  async evolve(
    userId: string,
    operation: EvolutionOperation,
    options: EvolveOptions,
  ): Promise<EvolutionResult> {
    validateEvolveInput(userId, operation, options);
    const body: Record<string, unknown> = {
      user_id: userId,
      operation,
    };
    if (options.content !== undefined) body.content = options.content;
    if (options.source !== undefined) body.source = options.source;
    if (options.confidence !== undefined) body.confidence = options.confidence;
    if (options.actionRelevant !== undefined)
      body.action_relevant = options.actionRelevant;
    if (options.entity !== undefined) body.entity = options.entity;
    if (options.attribute !== undefined) body.attribute = options.attribute;
    if (options.targetMemoryId !== undefined)
      body.target_memory_id = options.targetMemoryId;
    if (options.metadata !== undefined) body.metadata = options.metadata;
    if (options.noopReason !== undefined)
      body.noop_reason = options.noopReason;
    const data = await this.call<unknown>(
      "POST",
      "/v1/evolve",
      body,
      undefined,
      options.requestId,
      options.idempotencyKey,
    );
    return parseEvolutionResult(data);
  }

  async extractMemories(
    userId: string,
    turns: FormationTurn[],
    options: {
      mode?: FormationMode;
      sourceId?: string;
      maxMemories?: number;
      requestId?: string;
      idempotencyKey?: string;
    } = {},
  ): Promise<FormationResponse> {
    validateFormationInput(userId, turns, options);
    if (options.idempotencyKey !== undefined) {
      validateString(options.idempotencyKey, "idempotencyKey", {
        pattern: idempotencyKeyPattern,
      });
    }
    const url = new URL(this.baseUrl + "/v1/extract_memories");
    const headers: Record<string, string> = {
      authorization: `Bearer ${this.apiKey}`,
      "content-type": "application/json",
    };
    if (options.requestId) headers["x-request-id"] = options.requestId;
    if (options.idempotencyKey)
      headers["idempotency-key"] = options.idempotencyKey;
    const body: Record<string, unknown> = {
      user_id: userId,
      turns,
      mode: options.mode ?? "propose",
      max_memories: options.maxMemories ?? 10,
    };
    if (options.sourceId !== undefined) body.source_id = options.sourceId;

    const response = await this.fetchFn(url, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
    });
    let decoded: unknown;
    try {
      decoded = await response.json();
    } catch {
      throw new ApiError(response.status, "non_json", "non-JSON response");
    }
    if (
      typeof decoded !== "object" ||
      decoded === null ||
      Array.isArray(decoded)
    ) {
      throw new ApiError(
        response.status,
        "invalid_response",
        "response body must be a JSON object",
      );
    }
    const data = decoded as Record<string, unknown>;
    if ("run_id" in data && "status" in data) {
      return parseFormationResponse(data);
    }
    if (!response.ok) {
      throw new ApiError(
        response.status,
        String(data.code ?? "error"),
        String(data.message ?? `HTTP ${response.status}`),
        data.request_id as string | undefined,
      );
    }
    throw new ApiError(
      response.status,
      "invalid_response",
      "formation response is missing terminal status",
      data.request_id as string | undefined,
    );
  }

  async submitFormationJob(
    userId: string,
    turns: FormationTurn[],
    options: {
      idempotencyKey: string;
      mode?: FormationMode;
      sourceId?: string;
      maxMemories?: number;
      deadlineSeconds?: number;
      requestId?: string;
    },
  ): Promise<FormationJobSubmission> {
    validateFormationInput(userId, turns, options);
    validateString(options.idempotencyKey, "idempotencyKey", {
      pattern: idempotencyKeyPattern,
    });
    const deadlineSeconds = options.deadlineSeconds ?? 25;
    if (
      typeof deadlineSeconds !== "number" ||
      !Number.isFinite(deadlineSeconds) ||
      deadlineSeconds <= 0 ||
      deadlineSeconds > 300
    ) {
      throw new Error(
        "deadlineSeconds must be greater than 0 and at most 300",
      );
    }
    const body: Record<string, unknown> = {
      user_id: userId,
      turns,
      mode: options.mode ?? "propose",
      max_memories: options.maxMemories ?? 10,
      deadline_seconds: deadlineSeconds,
    };
    if (options.sourceId !== undefined) body.source_id = options.sourceId;
    const data = await this.call<unknown>(
      "POST",
      "/v1/formation/jobs",
      body,
      undefined,
      options.requestId,
      options.idempotencyKey,
    );
    return parseFormationJobSubmission(data);
  }

  async getFormationJob(
    jobId: string,
    requestId?: string,
  ): Promise<FormationJob> {
    validateString(jobId, "jobId", { pattern: formationJobIdPattern });
    const data = await this.call<unknown>(
      "GET",
      `/v1/formation/jobs/${encodeURIComponent(jobId)}`,
      undefined,
      undefined,
      requestId,
    );
    return parseFormationJob(data);
  }

  async recall(
    userId: string,
    query: string,
    options: {
      topK?: number;
      entity?: string;
      minConfidence?: number;
      minMemoryVersion?: number;
      minPrimaryWalLsn?: string;
      readConsistency?: ReadConsistency;
      requestId?: string;
    } = {},
  ): Promise<RecallResult> {
    const body: Record<string, unknown> = {
      user_id: userId,
      query,
      top_k: options.topK ?? 5,
    };
    if (options.entity !== undefined) body.entity = options.entity;
    if (options.minConfidence !== undefined)
      body.min_confidence = options.minConfidence;
    if (options.minMemoryVersion !== undefined)
      body.min_memory_version = options.minMemoryVersion;
    if (options.minPrimaryWalLsn !== undefined)
      body.min_primary_wal_lsn = options.minPrimaryWalLsn;
    if (
      options.readConsistency !== undefined &&
      options.readConsistency !== "default"
    )
      body.read_consistency = options.readConsistency;
    return this.call<RecallResult>(
      "POST",
      "/v1/recall",
      body,
      undefined,
      options.requestId,
    );
  }

  async recallForAction(
    userId: string,
    query: string,
    options: { topK?: number; requestId?: string } = {},
  ): Promise<Memory[]> {
    const decision = await this.evaluateAction(userId, query, options);
    return decision.memories;
  }

  async evaluateAction(
    userId: string,
    query: string,
    options: { topK?: number; requestId?: string } = {},
  ): Promise<ActionDecision> {
    return this.call<ActionDecision>(
      "POST",
      "/v1/recall_for_action",
      { user_id: userId, query, top_k: options.topK ?? 5 },
      undefined,
      options.requestId,
    );
  }

  async pendingConfirmations(userId: string): Promise<Memory[]> {
    const data = await this.call<{ memories: Memory[] }>(
      "GET",
      "/v1/pending_confirmations",
      undefined,
      { user_id: userId },
    );
    return data.memories;
  }

  /**
   * Record an explicit user confirmation for a pending memory. Closes the
   * ask -> confirm -> act loop: the fact becomes confirmed and passes
   * recallForAction. A memory outside this project's partition throws an
   * ApiError with status 404, indistinguishable from a missing one.
   */
  async confirm(
    userId: string,
    memoryId: string,
    requestId?: string,
    idempotencyKey?: string,
  ): Promise<Memory> {
    const data = await this.call<{ memory: Memory } & ConsistencyToken>(
      "POST",
      "/v1/confirm",
      { user_id: userId, memory_id: memoryId },
      undefined,
      requestId,
      idempotencyKey,
    );
    return {
      ...data.memory,
      memory_version: data.memory_version,
      primary_wal_lsn: data.primary_wal_lsn,
    };
  }

  async forget(
    userId: string,
    options: {
      memoryId?: string;
      entity?: string;
      attribute?: string;
      erasePartition?: boolean;
      confirmation?: string;
      requestId?: string;
      idempotencyKey?: string;
    },
  ): Promise<ForgetResponse> {
    if ((options.entity === undefined) !== (options.attribute === undefined)) {
      throw new Error("entity and attribute must be set together");
    }
    const modes =
      Number(options.memoryId !== undefined) +
      Number(options.entity !== undefined) +
      Number(options.erasePartition === true);
    if (modes !== 1) {
      throw new Error(
        "choose memoryId, entity+attribute, or erasePartition",
      );
    }
    if (
      options.erasePartition &&
      (options.confirmation !== userId || !options.idempotencyKey)
    ) {
      throw new Error(
        "partition erasure requires confirmation=userId and idempotencyKey",
      );
    }
    const body: Record<string, unknown> = {
      user_id: userId,
      erase_partition: options.erasePartition ?? false,
    };
    if (options.memoryId !== undefined) body.memory_id = options.memoryId;
    if (options.entity !== undefined) {
      body.entity = options.entity;
      body.attribute = options.attribute;
    }
    if (options.confirmation !== undefined)
      body.confirmation = options.confirmation;
    return this.call<ForgetResponse>(
      "POST",
      "/v1/forget",
      body,
      undefined,
      options.requestId,
      options.idempotencyKey,
    );
  }

  async reportExecution(
    userId: string,
    decisionId: string,
    actionName: string,
    status: ReceiptStatus,
    options: {
      idempotencyKey: string;
      externalRef?: string;
      errorCode?: string;
      requestId?: string;
    },
  ): Promise<ExecutionReceiptResponse> {
    const body: Record<string, unknown> = {
      user_id: userId,
      decision_id: decisionId,
      action_name: actionName,
      status,
    };
    if (options.externalRef !== undefined)
      body.external_ref = options.externalRef;
    if (options.errorCode !== undefined) body.error_code = options.errorCode;
    return this.call<ExecutionReceiptResponse>(
      "POST",
      "/v1/receipts",
      body,
      undefined,
      options.requestId,
      options.idempotencyKey,
    );
  }
}
