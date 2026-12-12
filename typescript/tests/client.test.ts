import { describe, expect, it, vi } from "vitest";
import { ApiError, CloudClient } from "../src/index.js";
import type { Memory } from "../src/index.js";

const memory: Memory = {
  id: "m1",
  content: "I'd like to come in Thursday afternoon.",
  user_id: "caller-1",
  epistemic_source: "user_stated",
  confidence: 0.95,
  corroboration_count: 1,
  action_relevant: true,
  requires_confirmation: false,
  confirmed: false,
  independent_corroboration: 1,
  injection_suspect: false,
  entity_key: "caller",
  attribute_key: "preferred_visit_day",
  valid_until: null,
  superseded_by: null,
};

function mockFetch(status: number, body: unknown) {
  return vi.fn(
    async () =>
      new Response(JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json" },
      }),
  ) as unknown as typeof fetch;
}

function clientWith(fetchFn: typeof fetch): CloudClient {
  return new CloudClient({
    baseUrl: "http://127.0.0.1:8080",
    apiKey: "cdb_test_key",
    fetchFn,
  });
}

describe("CloudClient", () => {
  it("rejects non-project keys at construction", () => {
    expect(
      () => new CloudClient({ baseUrl: "http://x", apiKey: "nope" }),
    ).toThrow("cdb_");
  });

  it("fails closed when constructed in browser code", () => {
    Object.defineProperty(globalThis, "window", {
      value: {},
      configurable: true,
    });
    try {
      expect(
        () =>
          new CloudClient({
            baseUrl: "https://api.contextdb.ai",
            apiKey: "cdb_test_key",
          }),
      ).toThrow("server-only");
    } finally {
      Reflect.deleteProperty(globalThis, "window");
    }
  });

  it("remember sends provenance and bearer auth", async () => {
    const fetchFn = mockFetch(200, {
      memory,
      memory_version: 3,
      primary_wal_lsn: "1A/2B",
    });
    const cdb = clientWith(fetchFn);
    const result = await cdb.remember("caller-1", "Thursday works", {
      source: "user_stated",
      confidence: 0.95,
      idempotencyKey: "remember-request-0001",
    });
    expect(result.id).toBe("m1");
    expect(result.memory_version).toBe(3);
    expect(result.primary_wal_lsn).toBe("1A/2B");
    const [url, init] = vi.mocked(fetchFn).mock.calls[0] as unknown as [
      URL,
      RequestInit,
    ];
    expect(url.pathname).toBe("/v1/remember");
    expect((init.headers as Record<string, string>).authorization).toBe(
      "Bearer cdb_test_key",
    );
    expect((init.headers as Record<string, string>)["idempotency-key"]).toBe(
      "remember-request-0001",
    );
    const sent = JSON.parse(String(init.body));
    expect(sent.source).toBe("user_stated");
    expect(sent.user_id).toBe("caller-1");
  });

  it("evolve sends only relevant fields and parses consistency", async () => {
    const fetchFn = mockFetch(200, {
      requested_operation: "update",
      applied_operation: "update",
      outcome: "updated",
      memory,
      previous_memory_ids: ["m0"],
      deleted_memory_ids: [],
      noop_reason: null,
      memory_version: 4,
      primary_wal_lsn: "1A/2B",
      request_id: "req-evolve",
    });
    const cdb = clientWith(fetchFn);
    const result = await cdb.evolve("caller-1", "update", {
      idempotencyKey: "evolve-request-0001",
      content: "Thursday works",
      source: "user_stated",
      targetMemoryId: "m0",
      metadata: { source: "formation" },
    });

    expect(result.outcome).toBe("updated");
    expect(result.memory?.memory_version).toBe(4);
    expect(result.previous_memory_ids).toEqual(["m0"]);
    const [url, init] = vi.mocked(fetchFn).mock.calls[0] as unknown as [
      URL,
      RequestInit,
    ];
    expect(url.pathname).toBe("/v1/evolve");
    expect((init.headers as Record<string, string>)["idempotency-key"]).toBe(
      "evolve-request-0001",
    );
    expect(JSON.parse(String(init.body))).toEqual({
      user_id: "caller-1",
      operation: "update",
      content: "Thursday works",
      source: "user_stated",
      target_memory_id: "m0",
      metadata: { source: "formation" },
    });
  });

  it("validates evolve operations, ids, metadata, and bounds", async () => {
    const fetchFn = mockFetch(200, {});
    const cdb = clientWith(fetchFn);

    await expect(
      cdb.evolve("caller-1", "noop", {
        idempotencyKey: "short",
        noopReason: "duplicate",
      }),
    ).rejects.toThrow("idempotencyKey");
    await expect(
      cdb.evolve("caller-1", "add", {
        idempotencyKey: "evolve-request-0002",
        content: "fact",
      } as never),
    ).rejects.toThrow("content and source");
    await expect(
      cdb.evolve("caller-1", "delete", {
        idempotencyKey: "evolve-request-0003",
        targetMemoryId: "memory-1",
        content: "must not be sent",
      }),
    ).rejects.toThrow("does not accept content");
    await expect(
      cdb.evolve("caller-1", "add", {
        idempotencyKey: "evolve-request-0004",
        content: "fact",
        source: "user_stated",
        metadata: { "invalid key": true },
      }),
    ).rejects.toThrow("metadata");
    expect(fetchFn).not.toHaveBeenCalled();
  });

  it("recall returns context and memories", async () => {
    const fetchFn = mockFetch(200, { context: "[...]", memories: [memory] });
    const cdb = clientWith(fetchFn);
    const result = await cdb.recall("caller-1", "when?", {
      minMemoryVersion: 3,
      minPrimaryWalLsn: "1A/2B",
      readConsistency: "replica_fallback",
    });
    expect(result.context).toBe("[...]");
    expect(result.memories).toHaveLength(1);
    const [, init] = vi.mocked(fetchFn).mock.calls[0] as unknown as [
      URL,
      RequestInit,
    ];
    expect(JSON.parse(String(init.body))).toMatchObject({
      min_memory_version: 3,
      min_primary_wal_lsn: "1A/2B",
      read_consistency: "replica_fallback",
    });
  });

  it("recallForAction returns the trusted list", async () => {
    const fetchFn = mockFetch(200, {
      decision_id: "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
      outcome: "act",
      memories: [memory],
      pending_confirmation_ids: [],
    });
    const cdb = clientWith(fetchFn);
    const result = await cdb.recallForAction("caller-1", "book it");
    expect(result[0].requires_confirmation).toBe(false);
  });

  it("evaluateAction returns the durable receipt target", async () => {
    const fetchFn = mockFetch(200, {
      decision_id: "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
      outcome: "abstain",
      memories: [],
      pending_confirmation_ids: [],
    });
    const cdb = clientWith(fetchFn);
    const result = await cdb.evaluateAction("caller-1", "book it");

    expect(result.decision_id).toBe(
      "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
    );
    expect(result.outcome).toBe("abstain");
  });

  it("reportExecution sends structured fields and an idempotency key", async () => {
    const fetchFn = mockFetch(200, {
      decision_id: "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
      outcome: "act",
      receipt: {
        id: "7ea64cc8-b53e-47e8-819a-84baf550888a",
        decision_id: "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
        action_name: "appointment.book",
        status: "succeeded",
        policy_alignment: "aligned",
        external_ref: "appt-42",
        error_code: null,
        request_id: "req-receipt",
        created_at: "2026-08-19T00:00:00+00:00",
      },
    });
    const cdb = clientWith(fetchFn);

    const result = await cdb.reportExecution(
      "caller-1",
      "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
      "appointment.book",
      "succeeded",
      {
        idempotencyKey: "receipt-request-0001",
        externalRef: "appt-42",
        requestId: "req-receipt",
      },
    );

    const [url, init] = vi.mocked(fetchFn).mock.calls[0] as unknown as [
      URL,
      RequestInit,
    ];
    expect(url.pathname).toBe("/v1/receipts");
    expect((init.headers as Record<string, string>)["idempotency-key"]).toBe(
      "receipt-request-0001",
    );
    expect(JSON.parse(String(init.body))).toMatchObject({
      action_name: "appointment.book",
      external_ref: "appt-42",
    });
    expect(result.receipt.policy_alignment).toBe("aligned");
  });

  it("pendingConfirmations passes user_id as a query parameter", async () => {
    const fetchFn = mockFetch(200, { memories: [] });
    const cdb = clientWith(fetchFn);
    await cdb.pendingConfirmations("caller-1");
    const [url] = vi.mocked(fetchFn).mock.calls[0] as unknown as [URL];
    expect(url.searchParams.get("user_id")).toBe("caller-1");
  });

  it("confirm posts user_id and memory_id and returns the memory", async () => {
    const fetchFn = mockFetch(200, { memory: { ...memory, confirmed: true } });
    const cdb = clientWith(fetchFn);
    const result = await cdb.confirm("caller-1", "m1");
    expect(result.confirmed).toBe(true);
    const [url, init] = vi.mocked(fetchFn).mock.calls[0] as unknown as [
      URL,
      RequestInit,
    ];
    expect(url.pathname).toBe("/v1/confirm");
    const sent = JSON.parse(String(init.body));
    expect(sent).toEqual({ user_id: "caller-1", memory_id: "m1" });
  });

  it("confirm surfaces foreign or missing memories as a 404 ApiError", async () => {
    const fetchFn = mockFetch(404, {
      code: "not_found",
      message: "memory not found in this partition",
    });
    const cdb = clientWith(fetchFn);
    const err = await cdb.confirm("caller-1", "other").catch((e: unknown) => e);
    expect((err as ApiError).status).toBe(404);
  });

  it("forget deletes one scoped memory", async () => {
    const fetchFn = mockFetch(200, {
      mode: "memory",
      deleted: 1,
      verified: null,
      request_id: "request-forget",
      memory_version: 7,
      primary_wal_lsn: "1A/2B",
    });
    const cdb = clientWith(fetchFn);

    const result = await cdb.forget("caller-1", {
      memoryId: "m1",
      idempotencyKey: "forget-request-0001",
    });

    const [url, init] = vi.mocked(fetchFn).mock.calls[0] as unknown as [
      URL,
      RequestInit,
    ];
    expect(url.pathname).toBe("/v1/forget");
    expect((init.headers as Record<string, string>)["idempotency-key"]).toBe(
      "forget-request-0001",
    );
    expect(JSON.parse(String(init.body))).toMatchObject({
      user_id: "caller-1",
      memory_id: "m1",
      erase_partition: false,
    });
    expect(result.deleted).toBe(1);
    expect(result.memory_version).toBe(7);
  });

  it("requires typed confirmation and idempotency for partition erasure", async () => {
    const cdb = clientWith(mockFetch(200, {}));
    await expect(
      cdb.forget("caller-1", { erasePartition: true }),
    ).rejects.toThrow("confirmation=userId");
  });

  it("extractMemories returns a named terminal provider failure", async () => {
    const fetchFn = mockFetch(502, {
      run_id: "form_1",
      status: "provider_error",
      mode: "propose",
      attempts: 2,
      candidates: [],
      memories: [],
      error_code: "provider_error",
      request_id: "req-form",
    });
    const cdb = clientWith(fetchFn);

    const result = await cdb.extractMemories("caller-1", [
      { speaker: "user", content: "I prefer Saturday." },
    ]);

    expect(result.status).toBe("provider_error");
    expect(result.attempts).toBe(2);
  });

  it("extractMemories sends mode, source id, and request id", async () => {
    const fetchFn = mockFetch(200, {
      run_id: "form_1",
      status: "no_memories",
      mode: "commit",
      attempts: 1,
      candidates: [],
      memories: [],
      error_code: null,
      request_id: "req-form",
    });
    const cdb = clientWith(fetchFn);

    await cdb.extractMemories(
      "caller-1",
      [{ speaker: "user", content: "Thanks." }],
      {
        mode: "commit",
        sourceId: "call-1",
        requestId: "req-form",
        idempotencyKey: "formation-request-0001",
      },
    );

    const [url, init] = vi.mocked(fetchFn).mock.calls[0] as unknown as [
      URL,
      RequestInit,
    ];
    expect(url.pathname).toBe("/v1/extract_memories");
    expect((init.headers as Record<string, string>)["x-request-id"]).toBe(
      "req-form",
    );
    expect((init.headers as Record<string, string>)["idempotency-key"]).toBe(
      "formation-request-0001",
    );
    expect(JSON.parse(String(init.body))).toMatchObject({
      user_id: "caller-1",
      mode: "commit",
      source_id: "call-1",
    });
  });

  it("parses operation-aware Formation and preserves implicit ADD", async () => {
    const candidateKey = `fmc_${"a".repeat(40)}`;
    const current = clientWith(
      mockFetch(200, {
        run_id: "form_1",
        status: "completed",
        mode: "commit",
        attempts: 1,
        candidates: [
          {
            content: null,
            quote: null,
            turn_indexes: [0],
            source: "user_stated",
            confidence: 0.9,
            action_relevant: false,
            entity: "profile",
            attribute: "nickname",
            operation: "delete",
            target_memory_id: "memory-1",
            noop_reason: null,
            candidate_key: candidateKey,
          },
        ],
        memories: [],
        memory_ids: [],
        operation_results: [
          {
            candidate_key: candidateKey,
            requested_operation: "delete",
            applied_operation: "delete",
            outcome: "deleted",
            memory_id: null,
            previous_memory_ids: [],
            deleted_memory_ids: ["memory-1"],
            target_memory_id: "memory-1",
            noop_reason: null,
          },
        ],
        operation_counts: { added: 0, updated: 0, deleted: 1, noop: 0 },
        memory_version: 9,
        primary_wal_lsn: "1A/2B",
        error_code: null,
        request_id: "req-form",
      }),
    );
    const parsed = await current.extractMemories("caller-1", [
      { speaker: "user", content: "Forget my nickname." },
    ]);
    expect(parsed.candidates[0].operation).toBe("delete");
    expect(parsed.candidates[0].candidate_key).toBe(candidateKey);
    expect(parsed.operation_results[0].deleted_memory_ids).toEqual([
      "memory-1",
    ]);

    const legacy = clientWith(
      mockFetch(200, {
        run_id: "form_legacy",
        status: "completed",
        mode: "propose",
        attempts: 1,
        candidates: [
          {
            content: "Customer prefers Saturday",
            quote: "I prefer Saturday",
            turn_indexes: [0],
            source: "user_stated",
            confidence: 0.9,
            action_relevant: true,
            entity: null,
            attribute: null,
          },
        ],
        memories: [],
        error_code: null,
        request_id: "req-legacy",
      }),
    );
    const legacyParsed = await legacy.extractMemories("caller-1", [
      { speaker: "user", content: "I prefer Saturday." },
    ]);
    expect(legacyParsed.candidates[0].operation).toBe("add");
    expect(legacyParsed.candidates[0].candidate_key).toBeNull();
    expect(legacyParsed.operation_results).toEqual([]);
    expect(legacyParsed.operation_counts).toEqual({});
  });

  it("rejects a partial Formation operation envelope", async () => {
    const cdb = clientWith(
      mockFetch(200, {
        run_id: "form_1",
        status: "completed",
        mode: "commit",
        attempts: 1,
        candidates: [],
        memories: [],
        memory_ids: [],
        operation_counts: { added: 0, updated: 0, deleted: 0, noop: 0 },
        memory_version: 0,
        primary_wal_lsn: null,
        error_code: null,
        request_id: "req-form",
      }),
    );
    await expect(
      cdb.extractMemories("caller-1", [
        { speaker: "user", content: "Thanks." },
      ]),
    ).rejects.toThrow("envelope is incomplete");
  });

  it("submits a bounded Formation job with required idempotency", async () => {
    const fetchFn = mockFetch(202, {
      job_id: "frm_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      status: "queued",
      request_id: "req-job",
    });
    const cdb = clientWith(fetchFn);

    const submitted = await cdb.submitFormationJob(
      "caller-1",
      [{ speaker: "user", content: "I prefer Saturday." }],
      {
        idempotencyKey: "formation-job-0001",
        mode: "commit",
        sourceId: "call-1",
        maxMemories: 4,
        deadlineSeconds: 20,
        requestId: "req-job",
      },
    );

    expect(submitted.status).toBe("queued");
    const [url, init] = vi.mocked(fetchFn).mock.calls[0] as unknown as [
      URL,
      RequestInit,
    ];
    expect(url.pathname).toBe("/v1/formation/jobs");
    expect((init.headers as Record<string, string>)["idempotency-key"]).toBe(
      "formation-job-0001",
    );
    expect(JSON.parse(String(init.body))).toMatchObject({
      user_id: "caller-1",
      mode: "commit",
      source_id: "call-1",
      max_memories: 4,
      deadline_seconds: 20,
    });
  });

  it("polls one Formation job without sending content", async () => {
    const jobId = `frm_${"a".repeat(32)}`;
    const fetchFn = mockFetch(200, {
      job_id: jobId,
      status: "running",
      mode: "propose",
      attempt_count: 1,
      provider_attempts: 1,
      max_attempts: 3,
      max_provider_attempts: 2,
      terminal_reason: null,
      error_code: null,
      accepted_count: 0,
      rejected_count: 0,
      provider: "mock",
      model: "injected",
      provider_latency_ms: 2,
      provider_cost_usd: null,
      elapsed_ms: 4,
      created_at: "2026-08-21T00:00:00+00:00",
      started_at: "2026-08-21T00:00:00+00:00",
      completed_at: null,
      attempts: [
        {
          attempt: 1,
          status: "running",
          provider_called: true,
          provider: "mock",
          model: "injected",
          latency_ms: 2,
          accepted_count: 0,
          rejected_count: 0,
          provider_cost_usd: null,
          error_code: null,
          failure_reason: null,
          started_at: "2026-08-21T00:00:00+00:00",
          finished_at: null,
        },
      ],
      result: null,
      request_id: "req-poll",
    });
    const cdb = clientWith(fetchFn);

    await cdb.getFormationJob(jobId, "req-poll");

    const [url, init] = vi.mocked(fetchFn).mock.calls[0] as unknown as [
      URL,
      RequestInit,
    ];
    expect(url.pathname).toBe(`/v1/formation/jobs/${jobId}`);
    expect(init.method).toBe("GET");
    expect(init.body).toBeUndefined();
    expect((init.headers as Record<string, string>)["x-request-id"]).toBe(
      "req-poll",
    );
  });

  it("rejects malformed Formation job IDs before transport", async () => {
    const fetchFn = mockFetch(200, {});
    const cdb = clientWith(fetchFn);
    await expect(cdb.getFormationJob("frm_1")).rejects.toThrow("jobId");
    expect(fetchFn).not.toHaveBeenCalled();
  });

  it("parses operation-aware asynchronous Formation results", async () => {
    const jobId = `frm_${"b".repeat(32)}`;
    const candidateKey = `fmc_${"c".repeat(40)}`;
    const cdb = clientWith(
      mockFetch(200, {
        job_id: jobId,
        status: "succeeded",
        mode: "commit",
        attempt_count: 1,
        provider_attempts: 1,
        max_attempts: 3,
        max_provider_attempts: 2,
        terminal_reason: "completed",
        error_code: null,
        accepted_count: 1,
        rejected_count: 0,
        provider: "mock",
        model: "injected",
        provider_latency_ms: 7,
        provider_cost_usd: 0,
        elapsed_ms: 9,
        created_at: "2026-08-21T00:00:00+00:00",
        started_at: "2026-08-21T00:00:00+00:00",
        completed_at: "2026-08-21T00:00:00+00:00",
        attempts: [],
        result: {
          mode: "commit",
          terminal_reason: "completed",
          candidates: [
            {
              content: "Customer prefers Sunday",
              quote: "Actually, Sunday",
              turn_indexes: [0],
              source: "user_stated",
              confidence: 0.95,
              action_relevant: true,
              entity: "caller",
              attribute: "preferred_visit_day",
              operation: "update",
              target_memory_id: "memory-1",
              noop_reason: null,
              candidate_key: candidateKey,
              accepted: true,
              candidate_index: 0,
              rejection_reason: null,
            },
          ],
          memory_ids: ["memory-2"],
          operation_results: [
            {
              candidate_key: candidateKey,
              requested_operation: "update",
              applied_operation: "update",
              outcome: "updated",
              memory_id: "memory-2",
              previous_memory_ids: ["memory-1"],
              deleted_memory_ids: [],
              target_memory_id: "memory-1",
              noop_reason: null,
            },
          ],
          operation_counts: { added: 0, updated: 1, deleted: 0, noop: 0 },
          memory_version: 10,
          primary_wal_lsn: "1A/2B",
          accepted_count: 1,
          rejected_count: 0,
          provider: "mock",
          model: "injected",
          turns: 1,
          provider_attempts: 1,
          provider_latency_ms: 7,
          provider_cost_usd: 0,
          error_code: null,
        },
        request_id: "req-job",
      }),
    );

    const job = await cdb.getFormationJob(jobId);
    expect(job.result?.candidates[0].operation).toBe("update");
    expect(job.result?.candidates[0].candidate_key).toBe(candidateKey);
    expect(job.result?.operation_results[0].previous_memory_ids).toEqual([
      "memory-1",
    ]);
    expect(job.result?.operation_counts.updated).toBe(1);
  });

  it("maps error responses to ApiError with code and request id", async () => {
    const fetchFn = mockFetch(401, {
      code: "unauthenticated",
      message: "unknown or revoked API key",
      request_id: "req-9",
    });
    const cdb = clientWith(fetchFn);
    const err = await cdb.recall("u", "q").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(401);
    expect((err as ApiError).code).toBe("unauthenticated");
    expect((err as ApiError).requestId).toBe("req-9");
  });

  it("maps non-JSON responses to a non_json error", async () => {
    const fetchFn = vi.fn(
      async () => new Response("boom", { status: 502 }),
    ) as unknown as typeof fetch;
    const cdb = clientWith(fetchFn);
    const err = await cdb.health().catch((e: unknown) => e);
    expect((err as ApiError).code).toBe("non_json");
  });

  it("sends X-Request-ID when provided", async () => {
    const fetchFn = mockFetch(200, {
      decision_id: "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
      outcome: "abstain",
      memories: [],
      pending_confirmation_ids: [],
    });
    const cdb = clientWith(fetchFn);
    await cdb.recallForAction("u", "q", { requestId: "req-77" });
    const [, init] = vi.mocked(fetchFn).mock.calls[0] as unknown as [
      URL,
      RequestInit,
    ];
    expect((init.headers as Record<string, string>)["x-request-id"]).toBe(
      "req-77",
    );
  });

  it("forwards optional space slug on remember, recall, getContext, and evaluateAction", async () => {
    const seen: Array<{ path: string; body: Record<string, unknown> }> = [];
    const fetchFn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input));
      const body = JSON.parse(String(init?.body ?? "{}")) as Record<
        string,
        unknown
      >;
      seen.push({ path: url.pathname, body });
      if (url.pathname === "/v1/remember") {
        return new Response(
          JSON.stringify({ memory, memory_version: 1, primary_wal_lsn: "0/1" }),
          { status: 200, headers: { "content-type": "application/json" } },
        );
      }
      if (url.pathname === "/v1/recall") {
        return new Response(
          JSON.stringify({ context: "shared fact", memories: [memory] }),
          { status: 200, headers: { "content-type": "application/json" } },
        );
      }
      if (url.pathname === "/v1/context") {
        return new Response(
          JSON.stringify({
            context: "shared fact",
            memories: [memory],
            working_memories: [],
            pending_confirmations: [],
            relations: [],
            experiential_memories: [],
            counts: {
              factual: 1,
              working: 0,
              pending_confirmations: 0,
              relations: 0,
              experiential: 0,
            },
            truncated: false,
            omitted_counts: {},
            memory_pressure: false,
            eviction_candidates: [],
          }),
          { status: 200, headers: { "content-type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          decision_id: "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
          outcome: "act",
          memories: [memory],
          pending_confirmation_ids: [],
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      );
    }) as unknown as typeof fetch;

    const cdb = clientWith(fetchFn);
    await cdb.remember("caller-1", "Use Vitest", {
      source: "user_stated",
      space: "eng-standards",
    });
    await cdb.recall("caller-1", "testing", { space: "eng-standards" });
    await cdb.getContext("caller-1", {
      query: "testing",
      space: "eng-standards",
    });
    await cdb.evaluateAction("caller-1", "testing", {
      entity: "repo",
      attribute: "runner",
      requireSlot: true,
      space: "eng-standards",
    });

    expect(seen.map((entry) => entry.path)).toEqual([
      "/v1/remember",
      "/v1/recall",
      "/v1/context",
      "/v1/recall_for_action",
    ]);
    for (const entry of seen) {
      expect(entry.body.space).toBe("eng-standards");
    }

    await expect(
      cdb.recall("caller-1", "q", { space: "BAD SPACE!" }),
    ).rejects.toThrow("space");
  });

  it("supports importMemories and exportMemories", async () => {
    const fetchFn = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            format_detected: "chatgpt",
            imported: 1,
            skipped: 0,
            dry_run: false,
            memory_ids: ["mem-1"],
            items_preview: [
              {
                content: "Prefers TypeScript",
                epistemic_source: "user_stated",
                confidence: 1,
                entity: null,
                attribute: null,
                action_relevant: false,
                confirmed: false,
                expires_at: null,
              },
            ],
            memory_version: 5,
            primary_wal_lsn: "1A/2B",
          }),
          { status: 200, headers: { "content-type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            schema: "cmf/v1",
            format: "markdown",
            user_id: "caller-1",
            exported_at: "2026-12-12T00:00:00Z",
            count: 1,
            counts: { factual: 1, working: 0, relations: 0 },
            markdown: "# MEMORY.md\n\n- Prefers TypeScript\n",
          }),
          { status: 200, headers: { "content-type": "application/json" } },
        ),
      ) as unknown as typeof fetch;

    const cdb = clientWith(fetchFn);
    const imported = await cdb.importMemories(
      "caller-1",
      { memories: [{ content: "Prefers TypeScript" }] },
      {
        format: "chatgpt",
        ttlSeconds: 3600,
        idempotencyKey: "import-ts-0001",
      },
    );
    expect(imported.format_detected).toBe("chatgpt");
    expect(imported.imported).toBe(1);
    expect(imported.memory_ids).toEqual(["mem-1"]);

    const exported = await cdb.exportMemories("caller-1", {
      format: "markdown",
      includeWorking: true,
    });
    expect(exported.format).toBe("markdown");
    expect(exported.count).toBe(1);
    expect(exported.markdown).toContain("Prefers TypeScript");

    const [importUrl, importInit] = vi.mocked(fetchFn).mock
      .calls[0] as unknown as [URL, RequestInit];
    expect(importUrl.pathname).toBe("/v1/memories/import");
    expect(
      (importInit.headers as Record<string, string>)["idempotency-key"],
    ).toBe("import-ts-0001");

    const [exportUrl, exportInit] = vi.mocked(fetchFn).mock
      .calls[1] as unknown as [URL, RequestInit];
    expect(exportUrl.pathname).toBe("/v1/memories/export");
    expect(JSON.parse(String(exportInit.body)).format).toBe("markdown");
  });
});
