// Asks a running copy of this app and saves the answers as examples:
//   npm run build && npm start, then: node scripts/record-examples.mjs http://localhost:3000
import { readFileSync, writeFileSync } from "node:fs";
import { SYSTEM } from "../lib/instruction.ts";

const base = process.argv[2] ?? "http://localhost:3000";
// Optional real names, when the endpoint uses its own: small=name medium=name large=name
const names = Object.fromEntries(process.argv.slice(3).map((x) => x.split("=")));
// The same rule as in bench/: input is counted from the text, because an endpoint may add text of its own.
const inputTokens = (task) => Math.ceil([...`${SYSTEM}${task}`].length / 4);
const TASKS = [
  {
    id: "complaint-reply",
    title: "Answer a complaint",
    task: "Write a reply to this customer. Apologise once, offer either a refund or a new lamp, and ask which one they prefer. Friendly, no more than 90 words, no discount code.\n\nCustomer: \"The lamp arrived two days late and the glass shade is cracked. It was a birthday present for my father, so I had nothing to give him. I am really disappointed.\"",
  },
  {
    id: "meeting-notes",
    title: "Find the to-dos in meeting notes",
    task: "List every to-do from these notes as: person, task, due date. If something is missing, write \"not stated\". Do not list things that are already done.\n\nNotes: Ana sent the new price list yesterday. Tom still has to call the printer about the banner, best before Thursday. The banner text is Ana's job, she wants to do it first thing tomorrow. Someone should book the van. Lea said the invoices are finished. Meeting was on Monday 11 January.",
  },
  {
    id: "product-text",
    title: "Write a product text",
    task: "Write a short product text for our online shop, 50 to 70 words, for people who know nothing about coffee. Facts: hand coffee grinder, steel burrs, 30 g, 18 settings, fits in a rucksack, no battery, 2 year guarantee. Do not invent other facts.",
  },
];

const file = new URL("../data/recorded.json", import.meta.url);
const saved = JSON.parse(readFileSync(file, "utf8"));
const out = [];
for (const t of TASKS) {
  // A saved example stays as it was. Remove it from the file to record it again.
  const old = saved.find((x) => x.id === t.id && x.task === t.task);
  if (old) {
    out.push(old);
    continue;
  }
  const res = await fetch(`${base}/api/compare`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ task: t.task }) });
  const events = (await res.text()).trim().split("\n").map((l) => JSON.parse(l));
  const answers = Object.fromEntries(events.filter((e) => e.type === "part").map((e) => [e.id, { ...e.data, model: names[e.id] ?? e.data.model, inputTokens: inputTokens(t.task) }]));
  if (Object.values(answers).filter((a) => !a.problem && !a.cut).length !== 3) throw new Error(`${t.id}: not three complete answers`);
  out.push({ ...t, date: new Date().toISOString().slice(0, 10), answers });
}
writeFileSync(file, `${JSON.stringify(out, null, 1)}\n`);
console.log(`saved ${out.length} examples`);
