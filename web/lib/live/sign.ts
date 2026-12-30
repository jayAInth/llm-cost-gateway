import "server-only";
import { createHmac, timingSafeEqual } from "node:crypto";
import { LiveError } from "./errors";
import { secret } from "./quota";

const mac = (purpose: string, body: string) => createHmac("sha256", secret()).update(`${purpose}\n${body}`).digest();

/** Signed state that a browser may hold between the steps of one run. It is readable, not secret. */
export function seal(purpose: string, data: unknown, minutes = 60): string {
  const body = Buffer.from(JSON.stringify({ d: data, e: Date.now() + minutes * 60_000 })).toString("base64url");
  return `${body}.${mac(purpose, body).toString("base64url")}`;
}
export function open<T>(purpose: string, token: unknown): T {
  const [body = "", sig = ""] = typeof token === "string" ? token.split(".") : [];
  const want = mac(purpose, body);
  const got = Buffer.from(sig, "base64url");
  if (got.length !== want.length || !timingSafeEqual(got, want)) throw new LiveError("forbidden");
  const { d, e } = JSON.parse(Buffer.from(body, "base64url").toString()) as { d: T; e: number };
  if (Date.now() > e) throw new LiveError("bad_input", "This run has expired. Start it again.");
  return d;
}
