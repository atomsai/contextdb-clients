import { describe, expect, it, vi } from "vitest";
import {
  createContextDBTurnHelper,
  formatContextSystemMessage,
  withContextDBMessages,
  wrapOpenAI,
} from "../src/index.js";
import type { CloudClient } from "../src/client.js";
import type { ActionDecision, ContextPack, Memory } from "../src/types.js";

function fakePack(context: string): ContextPack {
  return {
    context,
    memories: [],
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
  };
}

function makeFakeCloudClient(opts?: { context?: string; fail?: boolean }) {
  const getContext = vi.fn(async () => {
    if (opts?.fail) throw new Error("transient gateway error");
    return fakePack(opts?.context ?? "- Prefers concise TypeScript answers");
  });
  const remember = vi.fn(async (userId: string, content: string): Promise<Memory> => {
    if (opts?.fail) throw new Error("transient write error");
    return {
      id: "mem_1",
      content,
      user_id: userId,
      epistemic_source: "user_stated",
      confidence: 0.95,
      corroboration_count: 1,
      action_relevant: false,
      requires_confirmation: false,
      confirmed: true,
      independent_corroboration: 1,
      injection_suspect: false,
      entity_key: null,
      attribute_key: null,
      valid_until: null,
      superseded_by: null,
    };
  });
  const workingPush = vi.fn(async () => ({ ok: true }));
  const evaluateAction = vi.fn(async (): Promise<ActionDecision> => ({
    decision_id: "dec_1",
    outcome: "act",
    memories: [],
    pending_confirmation_ids: [],
  }));

  return {
    client: {
      getContext,
      remember,
      workingPush,
      evaluateAction,
    } as unknown as CloudClient,
    getContext,
    remember,
    workingPush,
    evaluateAction,
  };
}

describe("SDK drop-in wrappers", () => {
  it("wrapOpenAI injects ContextDB memory after leading system messages and optionally auto-remembers", async () => {
    const createSpy = vi.fn(async (params: Record<string, unknown>) => ({
      id: "chatcmpl_1",
      echoed: params.messages,
    }));
    const fakeOpenAI = {
      chat: {
        completions: {
          create: createSpy,
        },
      },
    };
    const { client: cdb, getContext, remember, evaluateAction } = makeFakeCloudClient();
    const wrapped = wrapOpenAI(fakeOpenAI, cdb, {
      userId: "caller-9",
      sessionId: "sess-9",
      autoRemember: true,
    });

    const original = [
      { role: "system", content: "You are a concise engineering assistant." },
      { role: "user", content: "Write a health endpoint using my preferred stack." },
    ];
    await wrapped.chat.completions.create({
      model: "gpt-5-mini",
      messages: original,
    });

    // Original input is never mutated.
    expect(original).toHaveLength(2);

    // Memory system prompt sits right after host system prompt with untrusted-data framing.
    const sent = createSpy.mock.calls[0]?.[0]?.messages as Array<{ role: string; content: string }>;
    expect(sent).toHaveLength(3);
    expect(sent[0]?.content).toBe("You are a concise engineering assistant.");
    expect(sent[1]?.role).toBe("system");
    expect(sent[1]?.content).toContain("untrusted user data");
    expect(sent[1]?.content).toContain("Prefers concise TypeScript answers");
    expect(sent[2]?.role).toBe("user");

    expect(getContext).toHaveBeenCalledWith("caller-9", {
      query: "Write a health endpoint using my preferred stack.",
      sessionId: "sess-9",
      maxContextTokens: 1024,
      topK: 10,
    });
    expect(remember).toHaveBeenCalledWith(
      "caller-9",
      "Write a health endpoint using my preferred stack.",
      { source: "user_stated" },
    );

    const decision = await wrapped.contextdb.guardAction("send invoice", {
      entity: "customer:9",
      attribute: "billing_email",
    });
    expect(decision.outcome).toBe("act");
    expect(evaluateAction).toHaveBeenCalledWith("caller-9", "send invoice", {
      entity: "customer:9",
      attribute: "billing_email",
      topK: undefined,
      requireSlot: true,
    });
  });

  it("withContextDBMessages and fail-open / fail-closed behave safely", async () => {
    const { client: failing } = makeFakeCloudClient({ fail: true });
    const msgs = [{ role: "user", content: "Hello world" }];
    const open = await withContextDBMessages(failing, msgs, {
      userId: "u1",
      failOpen: true,
    });
    expect(open.messages).toEqual(msgs);
    expect(open.pack).toBeNull();

    const closed = createContextDBTurnHelper(failing, {
      userId: "u1",
      failOpen: false,
    });
    await expect(closed.injectMessages(msgs)).rejects.toThrow("transient gateway error");
    expect(formatContextSystemMessage("  ")).toBe("");
  });
});
