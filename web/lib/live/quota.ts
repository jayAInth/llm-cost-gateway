import "server-only";
import { createHmac } from "node:crypto";
import { LiveError } from "./errors";

export type Quota = { limit: number; remaining: number; resetsAt: string };
type Counter = { key: string; limit: number };
export interface Store {
  /** Adds one to every counter, or to none. Returns the index of the first full counter, or -1. */
  take(counters: Counter[], expires: number): Promise<number>;
  give(keys: string[]): Promise<void>;
  read(key: string): Promise<number>;
}

const int = (k: string, d: number) => {
  const n = Number(process.env[k]);
  return Number.isInteger(n) && n >= 0 && process.env[k]?.trim() ? n : d;
};
const day = (now: Date) => now.toISOString().slice(0, 10);
const midnight = (now: Date) => new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1));

export class MemoryStore implements Store {
  private n = new Map<string, number>();
  async take(c: Counter[]) {
    const full = c.findIndex((x) => (this.n.get(x.key) ?? 0) >= x.limit);
    if (full < 0) for (const x of c) this.n.set(x.key, (this.n.get(x.key) ?? 0) + 1);
    return full;
  }
  async give(keys: string[]) {
    for (const k of keys) this.n.set(k, Math.max(0, (this.n.get(k) ?? 0) - 1));
  }
  async read(key: string) {
    return this.n.get(key) ?? 0;
  }
}

/** One small table shared by every server instance: string key `pk`, number `n`, TTL attribute `ttl`. */
export class DynamoStore implements Store {
  constructor(private table: string) {}
  private async sdk() {
    const m = await import("@aws-sdk/client-dynamodb");
    return { m, db: (shared.db ??= new m.DynamoDBClient({ maxAttempts: 2 })) as InstanceType<typeof m.DynamoDBClient> };
  }
  async take(c: Counter[], expires: number) {
    const { m, db } = await this.sdk();
    if (c.some((x) => x.limit < 1)) return c.findIndex((x) => x.limit < 1);
    try {
      await db.send(
        new m.TransactWriteItemsCommand({
          TransactItems: c.map((x) => ({
            Update: {
              TableName: this.table,
              Key: { pk: { S: x.key } },
              UpdateExpression: "ADD n :one SET #t = :ttl",
              ConditionExpression: "attribute_not_exists(n) OR n < :max",
              ExpressionAttributeNames: { "#t": "ttl" },
              ExpressionAttributeValues: { ":one": { N: "1" }, ":max": { N: String(x.limit) }, ":ttl": { N: String(expires) } },
            },
          })),
        }),
      );
      return -1;
    } catch (e) {
      if (e instanceof m.TransactionCanceledException) {
        const i = e.CancellationReasons?.findIndex((r) => r.Code === "ConditionalCheckFailed") ?? -1;
        if (i >= 0) return i;
      }
      throw e;
    }
  }
  async give(keys: string[]) {
    const { m, db } = await this.sdk();
    for (const k of keys)
      await db.send(
        new m.UpdateItemCommand({
          TableName: this.table,
          Key: { pk: { S: k } },
          UpdateExpression: "ADD n :minus",
          ConditionExpression: "n > :zero",
          ExpressionAttributeValues: { ":minus": { N: "-1" }, ":zero": { N: "0" } },
        }),
      );
  }
  async read(key: string) {
    const { m, db } = await this.sdk();
    const r = await db.send(new m.GetItemCommand({ TableName: this.table, Key: { pk: { S: key } } }));
    return Number(r.Item?.n?.N ?? 0);
  }
}

// Kept on globalThis: route files are bundled separately and must share one counter.
const shared = ((globalThis as Record<string, unknown>).__live ??= {}) as { store?: Store; db?: unknown };

function store(): Store {
  if (shared.store) return shared.store;
  const table = process.env.QUOTA_TABLE?.trim();
  if (table) return (shared.store = new DynamoStore(table));
  // Memory is not shared between server instances, so a public site must not rely on it.
  if (process.env.NODE_ENV === "production" && process.env.QUOTA_MEMORY_OK !== "1") throw new LiveError("limit_unavailable");
  return (shared.store = new MemoryStore());
}
export function useStore(s: Store | undefined) {
  shared.store = s;
}

export function secret(): string {
  const s = process.env.LIVE_SECRET?.trim();
  if (s && s.length >= 32) return s;
  if (process.env.NODE_ENV === "production" && process.env.QUOTA_MEMORY_OK !== "1") throw new LiveError("limit_unavailable");
  return "local-development-only-not-a-secret!!";
}

/** Proxies append the address they saw, so only the last TRUSTED_PROXY_HOPS entries can be believed. */
export function clientIp(h: Headers): string {
  const list = (h.get("x-forwarded-for") ?? "").split(",").map((x) => x.trim()).filter(Boolean);
  const ip = list[list.length - Math.max(1, int("TRUSTED_PROXY_HOPS", 1))] ?? list[0] ?? "local";
  // One household or server usually owns a whole IPv6 /64.
  return ip.includes(":") && !ip.includes(".") ? expand6(ip).slice(0, 4).join(":") : ip.replace(/^::ffff:/i, "");
}
function expand6(ip: string): string[] {
  const [a = "", b] = ip.toLowerCase().split("::");
  const head = a.split(":").filter(Boolean);
  const tail = (b ?? "").split(":").filter(Boolean);
  const mid = b === undefined ? [] : Array<string>(Math.max(0, 8 - head.length - tail.length)).fill("0");
  return [...head, ...mid, ...tail].map((x) => x.replace(/^0+(?=.)/, ""));
}

const app = () => process.env.APP_NAME?.trim() || "app";
/** The address is never stored: only a keyed hash that changes every day. */
const visitorKey = (h: Headers, now: Date) =>
  `${app()}#${day(now)}#v#${createHmac("sha256", secret()).update(`${day(now)}|${clientIp(h)}`).digest("base64url").slice(0, 22)}`;
const visitorLimit = () => int("LIMIT_PER_VISITOR", 10);

export async function takeQuota(h: Headers, now = new Date()): Promise<Quota & { refund: () => Promise<void> }> {
  const v = visitorKey(h, now);
  const g = `${app()}#${day(now)}#all`;
  const s = store();
  let full: number;
  try {
    full = await s.take([{ key: v, limit: visitorLimit() }, { key: g, limit: int("LIMIT_PER_DAY", 150) }], Math.floor(midnight(now).getTime() / 1000) + 86_400);
  } catch (e) {
    console.error("quota store failed", e instanceof Error ? e.name : "unknown");
    throw new LiveError("limit_unavailable");
  }
  if (full === 0) throw new LiveError("limit_visitor");
  if (full > 0) throw new LiveError("limit_global");
  let refunded = false;
  return {
    limit: visitorLimit(),
    remaining: Math.max(0, visitorLimit() - (await s.read(v).catch(() => 0))),
    resetsAt: midnight(now).toISOString(),
    refund: async () => {
      if (refunded) return;
      refunded = true;
      await s.give([v, g]).catch(() => console.error("quota refund failed"));
    },
  };
}

export async function readQuota(h: Headers, now = new Date()): Promise<Quota> {
  const used = await store().read(visitorKey(h, now));
  return { limit: visitorLimit(), remaining: Math.max(0, visitorLimit() - used), resetsAt: midnight(now).toISOString() };
}
