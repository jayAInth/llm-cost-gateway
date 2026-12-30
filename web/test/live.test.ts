import { createServer, type Server } from "node:http";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { z } from "zod";
import { askJson, forgetFull } from "../lib/live/llm";
import { clientIp, MemoryStore, takeQuota, useStore } from "../lib/live/quota";
import { liveRoute, liveStatus } from "../lib/live/route";
import { open, seal } from "../lib/live/sign";

let server: Server, replies: { status: number; body: unknown }[], calls: number;
beforeEach(async () => {
  calls = 0;
  forgetFull();
  replies = [];
  server = createServer((_q, r) => {
    calls++;
    const x = replies.shift() ?? { status: 200, body: { choices: [{ message: { content: '{"a":"ok"}' } }], usage: { prompt_tokens: 3, completion_tokens: 2 } } };
    r.writeHead(x.status, { "content-type": "application/json" }).end(JSON.stringify(x.body));
  });
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  vi.stubEnv("LLM_BASE_URL", `http://127.0.0.1:${(server.address() as { port: number }).port}/v1`);
  vi.stubEnv("LLM_API_KEY", "test-key-value");
  vi.stubEnv("LLM_MODEL", "m");
  vi.stubEnv("LIMIT_PER_VISITOR", "3");
  vi.stubEnv("LIMIT_PER_DAY", "5");
  vi.spyOn(console, "error").mockImplementation(() => {});
  useStore(new MemoryStore());
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
  server.close();
});
const schema = z.object({ a: z.string() });
const POST = liveRoute({
  input: z.object({ q: z.string().min(1, "Enter a question.") }),
  maxBytes: 200,
  run: async ({ q }, { step, signal }) => {
    step("ask", "Asking");
    const r = await askJson({ system: "s", user: q, schema, jsonSchema: {}, signal });
    step("ask", "Asking", "done");
    return r.data;
  },
});
const req = (body: unknown, ip = "1.1.1.1", h: Record<string, string> = {}) =>
  new Request("http://x/api", { method: "POST", headers: { "content-type": "application/json", "x-forwarded-for": ip, ...h }, body: typeof body === "string" ? body : JSON.stringify(body) });
const events = async (r: Response) => (await r.text()).trim().split("\n").map((l) => JSON.parse(l));
const left = async (ip: string) => (await (await liveStatus(req({}, ip))).json()).quota.remaining;

test("streams steps, then the result", async () => {
  const e = await events(await POST(req({ q: "hi" })));
  expect(e.map((x) => x.type)).toEqual(["quota", "step", "step", "result"]);
  expect(e[0].quota.remaining).toBe(2);
  expect(e.at(-1).data).toEqual({ a: "ok" });
});
test("stops a visitor at the limit, others continue until the global limit", async () => {
  const s = [];
  for (const ip of ["1.1.1.1", "1.1.1.1", "1.1.1.1", "1.1.1.1", "2.2.2.2", "3.3.3.3", "4.4.4.4"]) {
    const r = await POST(req({ q: "x" }, ip));
    s.push(r.status);
    await r.text();
  }
  expect(s).toEqual([200, 200, 200, 429, 200, 200, 429]);
  expect(calls).toBe(5);
});
test("parallel requests cannot pass the limit", async () => {
  const r = await Promise.all(Array.from({ length: 12 }, () => POST(req({ q: "x" })).then(async (r) => (await r.text(), r.status))));
  expect(r.filter((x) => x === 200)).toHaveLength(3);
});
test("a forged address in front does not give a new allowance", () => {
  expect(clientIp(new Headers({ "x-forwarded-for": "9.9.9.9, 1.1.1.1" }))).toBe("1.1.1.1");
  vi.stubEnv("TRUSTED_PROXY_HOPS", "2");
  expect(clientIp(new Headers({ "x-forwarded-for": "9.9.9.9, 1.1.1.1, 5.5.5.5" }))).toBe("1.1.1.1");
});
test("one IPv6 network is one visitor", () => {
  const a = clientIp(new Headers({ "x-forwarded-for": "2001:db8:1:2:3:4:5:6" }));
  expect(clientIp(new Headers({ "x-forwarded-for": "2001:0db8:1:2::9" }))).toBe(a);
  expect(clientIp(new Headers({ "x-forwarded-for": "2001:db8:1:3::9" }))).not.toBe(a);
});
test("bad, large and foreign requests are refused before they count", async () => {
  expect((await POST(req({ q: "" }))).status).toBe(400);
  expect((await POST(req("{"))).status).toBe(400);
  expect((await POST(req({ q: "x".repeat(300) }))).status).toBe(413);
  expect((await POST(req({ q: "x" }, "1.1.1.1", { "sec-fetch-site": "cross-site" }))).status).toBe(403);
  expect((await POST(req({ q: "x" }, "1.1.1.1", { "content-type": "text/plain" }))).status).toBe(403);
  expect(calls).toBe(0);
  expect(await left("1.1.1.1")).toBe(3);
});
test("a provider failure is refunded and its text and our key stay private", async () => {
  replies = [{ status: 500, body: { error: "SECRET test-key-value" } }, { status: 500, body: { error: "SECRET" } }];
  const t = await (await POST(req({ q: "x" }))).text();
  expect(t).toContain("model_failed");
  expect(t).not.toMatch(/SECRET|test-key-value/);
  expect(await left("1.1.1.1")).toBe(3);
});
test("retries one unreadable answer, then says so", async () => {
  const bad = { status: 200, body: { choices: [{ message: { content: "no json" } }] } };
  replies = [bad];
  expect((await events(await POST(req({ q: "x" })))).at(-1).type).toBe("result");
  replies = [bad, bad];
  expect((await events(await POST(req({ q: "x" })))).at(-1).code).toBe("bad_answer");
});
test("does not retry a refused key", async () => {
  replies = [{ status: 401, body: {} }];
  expect((await events(await POST(req({ q: "x" })))).at(-1).code).toBe("model_failed");
  expect(calls).toBe(1);
});
test("says when live answers are off", async () => {
  vi.stubEnv("LLM_API_KEY", "");
  expect((await POST(req({ q: "x" }))).status).toBe(503);
  expect((await (await liveStatus(req({}))).json()).live).toBe(false);
});
test("a public server without a shared store refuses instead of running unlimited", async () => {
  vi.stubEnv("NODE_ENV", "production");
  useStore(undefined);
  expect((await POST(req({ q: "x" }))).status).toBe(503);
  expect(calls).toBe(0);
});
test("a broken store refuses", async () => {
  useStore({ take: () => Promise.reject(new Error("down")), give: async () => {}, read: async () => 0 });
  await expect(takeQuota(new Headers())).rejects.toMatchObject({ code: "limit_unavailable" });
});
test("limits start again the next day", async () => {
  const h = new Headers({ "x-forwarded-for": "7.7.7.7" });
  for (let i = 0; i < 3; i++) await takeQuota(h, new Date("2026-12-30T23:59:00Z"));
  await expect(takeQuota(h, new Date("2026-12-30T23:59:30Z"))).rejects.toMatchObject({ code: "limit_visitor" });
  expect((await takeQuota(h, new Date("2026-12-31T00:00:01Z"))).remaining).toBe(2);
});
test("sealed state cannot be changed, reused elsewhere or kept forever", () => {
  const t = seal("run", { n: 1 });
  expect(open("run", t)).toEqual({ n: 1 });
  expect(() => open("other", t)).toThrow();
  expect(() => open("run", `${Buffer.from('{"d":{"n":9},"e":9e15}').toString("base64url")}.${t.split(".")[1]}`)).toThrow();
  expect(() => open("run", undefined)).toThrow();
  expect(() => open("run", seal("run", 1, -1))).toThrow("expired");
});
test("a slow answer keeps the connection open with empty lines", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  try {
    let finish: (v: { a: string }) => void = () => undefined;
    const slow = liveRoute({ input: z.object({}), charge: false, run: () => new Promise<{ a: string }>((r) => (finish = r)) });
    const body = (await slow(req({}))).text();
    await vi.advanceTimersByTimeAsync(24_000);
    finish({ a: "late" });
    const text = await body;
    expect(text.split("\n").filter((l) => !l.trim()).length).toBeGreaterThanOrEqual(5);
    expect(text.trim()).toBe('{"type":"result","data":{"a":"late"}}');
    expect(vi.getTimerCount()).toBe(0);
  } finally {
    vi.useRealTimers();
  }
});

/** A second and third model beside the first one. Records which model each call asked for. */
async function models(answer: (model: string, r: import("node:http").ServerResponse) => void) {
  const asked: string[] = [];
  const s = createServer((q, r) => {
    let b = "";
    q.on("data", (c) => (b += c)).on("end", () => {
      const model = JSON.parse(b).model as string;
      asked.push(model);
      answer(model, r);
    });
  });
  await new Promise<void>((r) => s.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${(s.address() as { port: number }).port}/v1`;
  vi.stubEnv("LLM_BASE_URL", base);
  vi.stubEnv("LLM_2_MODEL", "second");
  vi.stubEnv("LLM_3_BASE_URL", `${base}/`);
  vi.stubEnv("LLM_3_API_KEY", "other-key");
  vi.stubEnv("LLM_3_MODEL", "third");
  return { asked, close: () => (s.closeAllConnections(), s.close()) };
}
const good = (r: import("node:http").ServerResponse) => r.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify({ choices: [{ message: { content: '{"a":"ok"}' } }] }));
const ask = (timeoutMs?: number) => askJson({ system: "s", user: "u", schema, jsonSchema: {}, timeoutMs });

test("a full model hands over to the next one and is left alone until it has room", async () => {
  const m = await models((model, r) => (model === "third" ? good(r) : r.writeHead(429, { "retry-after": "120" }).end("{}")));
  expect((await ask()).usage.model).toBe("third");
  expect(m.asked).toEqual(["m", "second", "third"]);
  await ask();
  expect(m.asked.slice(3)).toEqual(["third"]);
  vi.spyOn(Date, "now").mockReturnValue(Date.now() + 121_000);
  await ask();
  expect(m.asked[4]).toBe("m");
  vi.mocked(Date.now).mockRestore();
  m.close();
});
test("a text that is too long for one model, a refused key and a broken answer go on to the next one", async () => {
  for (const status of [413, 401, 400, 503]) {
    const m = await models((model, r) => (model === "m" ? r.writeHead(status).end("{}") : good(r)));
    expect((await ask()).usage.model, String(status)).toBe("second");
    m.close();
  }
  const m = await models((model, r) => (model === "m" ? r.writeHead(200).end(JSON.stringify({ choices: [{ message: { content: "no json" } }] })) : good(r)));
  expect((await ask()).usage.model).toBe("second");
  m.close();
});
test("a model that never answers leaves time for the next one", async () => {
  const m = await models((model, r) => void (model === "m" ? 0 : good(r)));
  expect((await ask(9_500)).usage.model).toBe("second");
  m.close();
}, 12_000);
test("says busy when every model is full", async () => {
  const m = await models((_, r) => r.writeHead(429, { "retry-after": "60" }).end("{}"));
  await expect(ask()).rejects.toMatchObject({ code: "model_busy" });
  expect(m.asked).toEqual(["m", "second", "third"]);
  m.close();
});
test("waits a few seconds when every model is full for a moment", async () => {
  let n = 0;
  const m = await models((_, r) => (++n > 3 ? good(r) : r.writeHead(429, { "retry-after": n === 2 ? "1" : "600" }).end("{}")));
  expect((await ask()).usage.model).toBe("second");
  expect(m.asked).toEqual(["m", "second", "third", "second"]);
  m.close();
});
test("says that today's allowance is used up when every model is full for hours", async () => {
  const m = await models((_, r) => r.writeHead(429, { "retry-after": "7200" }).end("{}"));
  await expect(ask()).rejects.toMatchObject({ code: "limit_global" });
  m.close();
});
test("waits for a quick model before it uses the slow spare one, but not for hours", async () => {
  let after = "1";
  const m = await models((model, r) => (model === "third" || (after === "1" && m.asked.length > 2) ? good(r) : r.writeHead(429, { "retry-after": after }).end("{}")));
  vi.stubEnv("LLM_3_SPARE", "1");
  expect((await ask()).usage.model).toBe("m");
  forgetFull();
  after = "7200";
  expect((await ask()).usage.model).toBe("third");
  m.close();
});
