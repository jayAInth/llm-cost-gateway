// A local stand-in for the AI service. Words in the task choose its behaviour, so tests need no key.
import { createServer } from "node:http";

const port = Number(process.argv[2] ?? 4923);
const DELAY = { small: 150, medium: 500, large: 900 };
createServer(async (req, res) => {
  let raw = "";
  for await (const c of req) raw += c;
  const { model, messages } = JSON.parse(raw || "{}");
  const task = messages?.at(-1)?.content ?? "";
  const size = Object.keys(DELAY).find((s) => model?.endsWith(s)) ?? "small";
  const send = (status, body) => res.writeHead(status, { "content-type": "application/json" }).end(JSON.stringify(body));
  await new Promise((r) => setTimeout(r, task.includes("SLOW") && size !== "small" ? 8_000 : DELAY[size]));
  if (task.includes("FAIL-ALL") || (task.includes("FAIL-MEDIUM") && size === "medium")) return send(500, { error: "PRIVATE PROVIDER TEXT" });
  const cut = task.includes("CUT") && size === "small";
  const content = task.includes("HTML") ? "<img src=x onerror=alert(1)><b>bold</b>" : task.includes("JSON") && size !== "small" ? '{"ok": true}' : `Fake ${size} answer.`;
  send(200, { choices: [{ finish_reason: cut ? "length" : "stop", message: { role: "assistant", content } }], usage: { prompt_tokens: 100, completion_tokens: { small: 40, medium: 60, large: 80 }[size] } });
}).listen(port, "127.0.0.1", () => console.log(`fake AI service on ${port}`));
