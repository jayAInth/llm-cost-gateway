"use client";
import { ArrowLeft, ArrowRight, Download, ExternalLink, Search, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Dialog, Tabs } from "radix-ui";
import { useState } from "react";
import { type Advice, advise, type Costs, costsOf, monthlySaving, tableRows, toCsv, toTsv, usd } from "@/lib/decide";
import { type Comparison, comparisons, useSaved, withoutRun } from "@/lib/desk";
import { longDate } from "@/lib/examples";
import { type Answer, LABEL, shortModel, SIZES, type Size } from "@/lib/sizes";
import { Benchmark } from "./benchmark";
import { type ColumnDef, DataTable, type Sort, sorted } from "./data-table";
import { Bar, CopyButton, IconButton, Prose, seconds, SizeGlyph } from "./ui";

type Row = Comparison & { costs: Costs; advice: Advice };
type AnswerRow = { key: string; of: Row; size: Size; answer: Answer; cost?: number };
const SOURCES = ["All", "Yours", "Examples"] as const;
const VERDICTS = ["Any verdict", "Good enough", "Not enough", "Not judged"] as const;
const verdictOf = (r: AnswerRow) => (r.answer.problem ? "No answer" : r.of.verdicts[r.size] === undefined ? "Not judged" : r.of.verdicts[r.size] ? "Good enough" : "Not enough");
const address = (c: Comparison) => (c.example ? `/?example=${c.id}` : `/?run=${c.id}`);
const day = (iso: string) => longDate(iso.slice(0, 10));

const Title = ({ c }: { c: Comparison }) => (
  <>
    <span className="ellipsis">{c.title}</span>
    {c.example && <span className="chip">Example</span>}
  </>
);

export function Results() {
  const router = useRouter();
  const view = useSearchParams().get("view") ?? "";
  const [saved, setSaved, loaded] = useSaved();
  const [source, setSource] = useState<(typeof SOURCES)[number]>("All");
  const [words, setWords] = useState("");
  const [sizes, setSizes] = useState<Size[]>([...SIZES]);
  const [verdict, setVerdict] = useState<(typeof VERDICTS)[number]>("Any verdict");
  const [answerSort, setAnswerSort] = useState<Sort>({ id: "", down: false });
  const [open, setOpen] = useState<string>();

  const all: Row[] = comparisons(saved).map((c) => {
    const costs = costsOf(c.answers, saved.prices);
    return { ...c, costs, advice: advise(c.answers, c.verdicts, costs) };
  });
  const find = words.trim().toLowerCase();
  const rows = all.filter((c) => (source === "All" || (source === "Examples") === Boolean(c.example)) && (!find || `${c.title}\n${c.task}`.toLowerCase().includes(find)));
  const answers: AnswerRow[] = rows
    .flatMap((of) => SIZES.flatMap((size) => (of.answers[size] ? [{ key: `${of.id}-${size}`, of, size, answer: of.answers[size], cost: of.costs[size] }] : [])))
    .filter((r) => sizes.includes(r.size) && (verdict === "Any verdict" || verdictOf(r) === verdict));

  const maxMonth = Math.max(0, ...rows.flatMap((r) => SIZES.map((s) => (r.costs[s] ?? 0) * r.volume)));
  const maxCost = Math.max(0, ...answers.map((r) => r.cost ?? 0));
  const saving = (r: Row) => (r.advice.size ? monthlySaving(r.costs, r.advice.size, r.volume) : undefined);
  const mine = all.filter((r) => !r.example && r.advice.kind === "pick");
  const known = mine.map(saving).filter((s) => s !== undefined);

  const byComparison: ColumnDef<Row>[] = [
    {
      id: "task",
      label: "Task",
      sort: (r) => r.title.toLowerCase(),
      cell: (r) => (
        <Link href={address(r)} className="row-link">
          <Title c={r} />
        </Link>
      ),
    },
    { id: "volume", label: "Times a month", number: true, sort: (r) => r.volume, cell: (r) => r.volume.toLocaleString("en-US") },
    ...SIZES.map(
      (s): ColumnDef<Row> => ({
        id: s,
        label: `${LABEL[s]} a month`,
        number: true,
        sort: (r) => (r.costs[s] === undefined ? undefined : r.costs[s] * r.volume),
        cell: (r) => (
          <span className="with-bar">
            <Bar value={r.costs[s] === undefined ? undefined : r.costs[s] * r.volume} max={maxMonth} strong={r.advice.size === s} />
            {r.costs[s] === undefined ? <span className="muted">{!r.answers[s] ? "None" : r.answers[s].problem ? "No answer" : "No price"}</span> : usd(r.costs[s] * r.volume)}
          </span>
        ),
      }),
    ),
    {
      id: "choice",
      label: "Recommended",
      sort: (r) => (r.advice.size ? SIZES.indexOf(r.advice.size) : undefined),
      cell: (r) =>
        r.advice.size ? (
          <span className="model-cell">
            <SizeGlyph size={r.advice.size} /> {LABEL[r.advice.size]}
          </span>
        ) : (
          <span className="muted">{r.advice.kind === "none" ? "None" : "Not judged"}</span>
        ),
    },
    {
      id: "saving",
      label: "Saving a month",
      number: true,
      sort: saving,
      cell: (r) => {
        const s = saving(r);
        return s === undefined ? <span className="muted">{r.advice.size ? "Not known" : "None yet"}</span> : <b className={s > 0 ? "good" : undefined}>{usd(Math.max(0, s))}</b>;
      },
    },
    {
      id: "delete",
      label: "Delete",
      cell: (r) =>
        r.example ? null : (
          <IconButton label={`Delete: ${r.title}`} onClick={() => setSaved((s) => withoutRun(s, r.id))}>
            <Trash2 size={16} />
          </IconButton>
        ),
    },
  ];
  const byAnswer: ColumnDef<AnswerRow>[] = [
    {
      id: "task",
      label: "Task",
      sort: (r) => r.of.title.toLowerCase(),
      cell: (r) => (
        <button type="button" className="row-link" onClick={() => setOpen(r.key)}>
          <Title c={r.of} />
          <span className="sr">{LABEL[r.size]}, details</span>
        </button>
      ),
    },
    {
      id: "model",
      label: "Model",
      sort: (r) => SIZES.indexOf(r.size),
      cell: (r) => (
        <span className="model-cell">
          <SizeGlyph size={r.size} /> {LABEL[r.size]} <small>{shortModel(r.answer.model)}</small>
        </span>
      ),
    },
    { id: "input", label: "Input", number: true, sort: (r) => r.answer.inputTokens || undefined, cell: (r) => tokens(r.answer.inputTokens) },
    { id: "output", label: "Output", number: true, sort: (r) => r.answer.outputTokens || undefined, cell: (r) => tokens(r.answer.outputTokens) },
    { id: "time", label: "Time", number: true, sort: (r) => r.answer.ms, cell: (r) => (r.answer.ms === undefined ? <span className="muted">Not recorded</span> : seconds(r.answer.ms)) },
    {
      id: "cost",
      label: "Cost",
      number: true,
      sort: (r) => r.cost,
      cell: (r) => (
        <span className="with-bar">
          <Bar value={r.cost} max={maxCost} strong={r.of.advice.size === r.size} />
          {r.cost === undefined ? <span className="muted">Not known</span> : usd(r.cost)}
        </span>
      ),
    },
    { id: "verdict", label: "Verdict", sort: verdictOf, cell: (r) => <Verdict text={verdictOf(r)} /> },
  ];

  const download = () => {
    const url = URL.createObjectURL(new Blob([toCsv(tableRows(rows, saved.prices))], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "model-comparisons.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1_000);
  };
  const clear = () => {
    setSource("All");
    setWords("");
    setSizes([...SIZES]);
    setVerdict("Any verdict");
  };
  const nothing =
    source === "Yours" && !saved.runs.length ? (
      <>
        <h2>No comparisons of your own yet</h2>
        <p>They appear here as soon as the first answer is ready, and stay until you close this browser tab.</p>
        <Link href="/" className="button main">
          Compare a task
        </Link>
      </>
    ) : (
      <>
        <h2>Nothing matches these filters</h2>
        <button type="button" className="button" onClick={clear}>
          Clear filters
        </button>
      </>
    );

  const search = (
    <label className="search">
      <Search size={16} />
      <span className="sr">Search tasks</span>
      <input type="search" value={words} placeholder="Search tasks" onChange={(e) => setWords(e.target.value)} />
    </label>
  );
  const from = (
    <div className="segments" role="group" aria-label="Source">
      {SOURCES.map((s) => (
        <button key={s} type="button" aria-pressed={source === s} onClick={() => setSource(s)}>
          {s}
        </button>
      ))}
    </div>
  );

  // Previous and next follow the order in the table.
  const inOrder = sorted(answers, byAnswer, answerSort);
  const at = inOrder.findIndex((r) => r.key === open);
  return (
    <div className="page results">
      <h1>Results</h1>
      <Tabs.Root defaultValue={["answers", "benchmark"].includes(view) ? view : "comparisons"}>
        <Tabs.List className="tab-list" aria-label="Kind of result">
          <Tabs.Trigger value="comparisons">Comparisons</Tabs.Trigger>
          <Tabs.Trigger value="answers">Answers</Tabs.Trigger>
          <Tabs.Trigger value="benchmark">Benchmark</Tabs.Trigger>
        </Tabs.List>
        <Tabs.Content value="comparisons">
          <div className="filters">
            {search}
            {from}
            <div className="filters-end">
              <CopyButton text={toTsv(tableRows(rows, saved.prices))} label="Copy table">
                Copy table
              </CopyButton>
              <button type="button" className="button" onClick={download} disabled={!rows.length}>
                <Download size={16} /> Download CSV
              </button>
            </div>
          </div>
          {loaded && <DataTable label="Comparisons" rows={rows} columns={byComparison} start={{ id: "", down: false }} rowKey={(r) => r.id} onOpen={(r) => router.push(address(r))} empty={nothing} />}
          {mine.length > 0 && (
            <p className="total">
              {known.length ? (
                <>
                  <strong>{usd(known.reduce((x, y) => x + Math.max(0, y), 0))} less a month</strong> for your own tasks together, compared with using Large for all of them (estimate).
                  {known.length < mine.length && " Tasks with a missing price are not included."}
                </>
              ) : (
                "Set prices to see the saving."
              )}
            </p>
          )}
        </Tabs.Content>
        <Tabs.Content value="answers">
          <div className="filters">
            {search}
            {from}
            <div className="segments" role="group" aria-label="Models">
              {SIZES.map((s) => (
                <button key={s} type="button" aria-pressed={sizes.includes(s)} onClick={() => setSizes((x) => (x.includes(s) ? x.filter((y) => y !== s) : [...x, s]))}>
                  {LABEL[s]}
                </button>
              ))}
            </div>
            <label className="select">
              <span className="sr">Verdict</span>
              <select value={verdict} onChange={(e) => setVerdict(e.target.value as typeof verdict)}>
                {VERDICTS.map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </label>
          </div>
          {loaded && <DataTable label="Answers" rows={answers} columns={byAnswer} start={answerSort} onSort={setAnswerSort} rowKey={(r) => r.key} onOpen={(r) => setOpen(r.key)} empty={nothing} />}
        </Tabs.Content>
        <Tabs.Content value="benchmark">
          <Benchmark />
        </Tabs.Content>
      </Tabs.Root>
      <Details row={inOrder[at]} onClose={() => setOpen(undefined)} previous={inOrder[at - 1] && (() => setOpen(inOrder[at - 1]!.key))} next={inOrder[at + 1] && (() => setOpen(inOrder[at + 1]!.key))} />
    </div>
  );
}

const tokens = (n: number) => (n > 0 ? `${n.toLocaleString("en-US")} tok` : <span className="muted">Unknown</span>);
const Verdict = ({ text }: { text: string }) => <span className={`verdict-tag ${{ "Good enough": "good", "Not enough": "bad", "No answer": "bad" }[text] ?? "muted"}`}>{text}</span>;

function Details({ row, onClose, previous, next }: { row?: AnswerRow; onClose: () => void; previous?: () => void; next?: () => void }) {
  return (
    <Dialog.Root open={row !== undefined} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content className="drawer" aria-describedby={undefined}>
          {row && (
            <>
              <header>
                <div>
                  <Dialog.Title>{row.of.title}</Dialog.Title>
                  <p>
                    <span className="chip">
                      <SizeGlyph size={row.size} /> {LABEL[row.size]}
                    </span>
                    <span className="chip">{shortModel(row.answer.model)}</span>
                    {row.of.example && <span className="chip">Example</span>}
                  </p>
                </div>
                <Dialog.Close asChild>
                  <button type="button" className="icon-button" aria-label="Close">
                    <X size={18} />
                  </button>
                </Dialog.Close>
              </header>
              <div className="drawer-body" tabIndex={0} role="group" aria-label="Details">
                <dl className="tiles">
                  {(
                    [
                      ["Cost each time", row.cost === undefined ? "Not known" : usd(row.cost)],
                      ["Cost a month", row.cost === undefined ? "Not known" : usd(row.cost * row.of.volume)],
                      ["Tokens in, out", row.answer.outputTokens ? `${row.answer.inputTokens.toLocaleString("en-US")}, ${row.answer.outputTokens.toLocaleString("en-US")}` : "Unknown"],
                      ["Time", row.answer.ms === undefined ? "Not recorded" : seconds(row.answer.ms)],
                    ] as const
                  ).map(([k, v]) => (
                    <div key={k}>
                      <dt>{k}</dt>
                      <dd>{v}</dd>
                    </div>
                  ))}
                </dl>
                <dl className="facts">
                  <div>
                    <dt>Verdict</dt>
                    <dd>
                      <Verdict text={verdictOf(row)} />
                    </dd>
                  </div>
                  <div>
                    <dt>Date</dt>
                    <dd>{day(row.of.date)}</dd>
                  </div>
                  <div>
                    <dt>Times a month</dt>
                    <dd>{row.of.volume.toLocaleString("en-US")}</dd>
                  </div>
                </dl>
                <h3>Task</h3>
                <p className="answer quote">{row.of.task}</p>
                <div className="drawer-title">
                  <h3>Answer</h3>
                  {!row.answer.problem && <CopyButton text={row.answer.text} label="Copy answer" />}
                </div>
                <p className="answer">{row.answer.problem ?? <Prose text={row.answer.text} />}</p>
              </div>
              <footer>
                <Link href={address(row.of)} className="button">
                  <ExternalLink size={16} /> Open comparison
                </Link>
                <span>
                  <button type="button" className="icon-button" aria-label="Previous answer" disabled={!previous} onClick={previous}>
                    <ArrowLeft size={18} />
                  </button>
                  <button type="button" className="icon-button" aria-label="Next answer" disabled={!next} onClick={next}>
                    <ArrowRight size={18} />
                  </button>
                </span>
              </footer>
            </>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
