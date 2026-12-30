"use client";
import { ChevronDown, FolderOpen, Info, Plus, SquarePen, User } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { DropdownMenu as M } from "radix-ui";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { wholeNumber } from "@/lib/checks";
import { advise, costsOf, parsePrice, priceText, usd } from "@/lib/decide";
import { type Desk, deskOf, EMPTY_DESK, firstLine, NEW, useSaved, withRun } from "@/lib/desk";
import { EXAMPLES, exampleById, longDate } from "@/lib/examples";
import { useLive } from "@/lib/live/use-live";
import { type Answers, LABEL, MAX_TASK, SIZES, type Size } from "@/lib/sizes";
import { Column } from "./column";
import { Composer } from "./composer";
import { Decision } from "./decision";
import { usePhone } from "./ui";

export function ToolFromAddress() {
  const q = useSearchParams();
  return <Tool example={q.get("example")} run={q.get("run")} />;
}

type Current = { id: string; from: string; task: string; at: string; asked: Size[]; desk: Desk };

export function Tool(address: { example?: string | null; run?: string | null }) {
  const router = useRouter();
  const phone = usePhone();
  const live = useLive<{ answered: number }>("/api/compare");
  const [saved, setSaved, loaded] = useSaved();
  const [current, setCurrent] = useState<Current>();
  const [fieldError, setFieldError] = useState<string>();
  const [tab, setTab] = useState<Size>("small");
  const [elapsed, setElapsed] = useState(0);
  const [wholeTask, setWholeTask] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  const example = exampleById(address.example ?? null);
  const inAddress = example?.id ?? saved.runs.find((r) => r.id === address.run)?.id;
  const view = inAddress ?? saved.open;
  const running = live.status === "running";
  const started = saved.runs.some((r) => r.id === current?.id);
  // While a comparison runs, the page it was started from shows it.
  const pending = running && current !== undefined && (view === current.from || view === current.id);
  const id = pending && started ? current.id : view;
  const desk = deskOf(saved, id);
  const run = saved.runs.find((r) => r.id === id) ?? (example && id === example.id ? { id, task: example.task, answers: example.answers, at: example.date, asked: [...SIZES] } : undefined);
  const blank = pending && !started;
  const answers: Answers = blank ? (live.parts as Answers) : (run?.answers ?? {});
  const verdicts = blank ? {} : desk.verdicts;
  const task = blank ? current.task : run?.task;
  const ready = SIZES.filter((s) => answers[s]).length;
  const asked = saved.columns.length;
  const costs = costsOf(answers, saved.prices);
  // A single bar would always be full and say nothing.
  const maxCost = Object.keys(costs).length > 1 ? Math.max(...Object.values(costs)) : 0;
  const advice = advise(answers, verdicts, costs);
  const volume = wholeNumber(desk.volume);
  const over = desk.task.trim().length - MAX_TASK;
  const change = (d: Partial<Desk>) => setSaved((s) => ({ ...s, desks: { ...s.desks, [id]: { ...deskOf(s, id), ...d } } }));

  // The first usable answer turns the request into a comparison of its own. Until then nothing on the page is replaced.
  const here = view === current?.from;
  useEffect(() => {
    const parts = live.parts as Answers;
    if (!current || !Object.values(parts).some((a) => !a.problem)) return;
    setSaved((s) => {
      const isNew = !s.runs.some((r) => r.id === current.id);
      const next = withRun(s, { id: current.id, task: current.task, answers: parts, at: current.at, asked: current.asked }, { ...current.desk, verdicts: {} });
      if (!isNew) return next;
      // The page it came from goes back to what it was: an empty form, or its own text.
      const origin = s.runs.find((r) => r.id === current.from);
      const desks = { ...next.desks };
      if (origin && desks[origin.id]) desks[origin.id] = { ...desks[origin.id]!, task: origin.task };
      else delete desks[current.from];
      return { ...next, desks, open: here ? current.id : s.open };
    });
    if (here && inAddress) router.push("/", { scroll: false });
  }, [live.parts, current, setSaved]); // eslint-disable-line react-hooks/exhaustive-deps -- the view matters only when an answer arrives

  useEffect(() => {
    if (!running) return;
    const start = Date.now();
    setElapsed(0);
    const t = setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1_000)), 1_000);
    return () => clearInterval(t);
  }, [running]);

  // Move to the result once, but never away from someone who is already reading, marking or typing the next task.
  const justFinished = useRef(false);
  const untouched = desk.task.trim() === run?.task;
  useEffect(() => {
    if (running) justFinished.current = true;
    else if (justFinished.current) {
      justFinished.current = false;
      const at = document.activeElement;
      if (run && (!at || at === document.body || (at.closest("form") && untouched))) heading.current?.focus();
    }
  }, [running]); // eslint-disable-line react-hooks/exhaustive-deps -- runs once, when the comparison ends
  useEffect(() => {
    if (example) heading.current?.focus();
    setWholeTask(false);
  }, [example]);

  const submit = async () => {
    if (running) return;
    const text = desk.task.trim();
    if (!text || over > 0) {
      setFieldError(text ? `Shorten the text by ${over.toLocaleString("en-US")} characters.` : "Paste a task first.");
      field.current?.focus();
      return;
    }
    setFieldError(undefined);
    setCurrent({ id: crypto.randomUUID(), from: id, task: text, at: new Date().toISOString(), asked: saved.columns, desk });
    await live.run({ task: text, sizes: saved.columns });
  };
  const startNew = () => {
    live.reset();
    setFieldError(undefined);
    setSaved((s) => ({ ...s, open: NEW, desks: { ...s.desks, [NEW]: { ...EMPTY_DESK, volume: desk.volume } } }));
    if (address.example || address.run) router.push("/", { scroll: false });
    field.current?.focus();
  };
  const setColumn = (from: Size, to: Size) => {
    setSaved((s) => ({ ...s, columns: s.columns.map((c) => (c === from ? to : c === to ? from : c)) }));
    setTab(to);
  };
  const remove = (size: Size) => {
    const columns = saved.columns.filter((c) => c !== size);
    setSaved((s) => ({ ...s, columns }));
    if (tab === size) setTab(columns[0]!);
  };
  const tabPrice = (s: Size) => {
    const model = live.live?.models?.[s];
    const p = model && priceText(model, saved.prices);
    const [i, o] = p ? [parsePrice(p.input), parsePrice(p.output)] : [null, null];
    return i === null || o === null ? "Price not set" : `${usd(i)} / ${usd(o)}`;
  };
  const missing = SIZES.find((s) => !saved.columns.includes(s));
  const shownTab = saved.columns.includes(tab) ? tab : saved.columns[0]!;
  const tabKeys = (e: KeyboardEvent) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    const next = saved.columns.at((saved.columns.indexOf(shownTab) + step) % saved.columns.length)!;
    setTab(next);
    document.getElementById(`tab-${next}`)?.focus();
  };
  /** Opens the settings of the first column that needs a price. */
  const showPrices = () => {
    const button = document.querySelector<HTMLElement>('[data-price="missing"]');
    const size = button?.closest(".column")?.id.replace("column-", "") as Size | undefined;
    if (size) setTab(size);
    requestAnimationFrame(() => button?.click());
  };

  const off =
    live.live && !live.live.ready
      ? live.live.message
      : live.quota?.remaining === 0
        ? "You have used today's free comparisons. They return at midnight UTC. The saved examples still work."
        : undefined;
  const mine = current !== undefined && (view === current.from || view === current.id);
  const problem = fieldError ?? (mine && live.status === "failed" && live.error?.code === "bad_input" ? live.error.message : undefined);
  const failure = mine && live.status === "failed" && live.error?.code !== "bad_input" ? live.error?.message : undefined;
  const stopped = mine && live.status === "idle" && live.error?.code === "cancelled";
  const info = stopped
    ? run && run.id === current?.id
      ? "Stopped. Answers that were ready are kept."
      : "Stopped. Your text is still here."
    : run && !pending && desk.task.trim() !== run.task
      ? "These answers belong to your earlier text. Press Compare for the new one."
      : undefined;
  const active = new Set(live.steps.filter((s) => s.state === "active").map((s) => s.id));
  const showsResult = Boolean(run) || pending;
  const title = pending ? `Comparing: ${ready} of ${asked} ready` : example && run ? example.title : run ? "Your comparison" : "New comparison";

  return (
    <div className="room">
      <div className="bar-row">
        <button type="button" className="button" onClick={startNew} aria-label="New comparison">
          <SquarePen size={16} /> <span className="wide">New</span>
        </button>
        <OpenMenu current={id} runs={saved.runs.map((r) => ({ id: r.id, title: firstLine(r.task) }))} />
        <h1 ref={heading} tabIndex={-1}>
          {title}
        </h1>
        {missing && (
          <button type="button" className="button" disabled={running} onClick={() => setSaved((s) => ({ ...s, columns: SIZES.filter((x) => x === missing || s.columns.includes(x)) }))} aria-label={`Add ${LABEL[missing]}`}>
            <Plus size={16} /> <span className="wide">Add {LABEL[missing]}</span>
          </button>
        )}
        <div className="times">
          <label htmlFor="volume">Times a month</label>
          <input id="volume" inputMode="numeric" value={desk.volume} onChange={(e) => change({ volume: e.target.value })} aria-invalid={volume === null} aria-describedby={volume === null ? "volume-error" : undefined} />
          {volume === null && (
            <p id="volume-error" className="error">
              Enter a whole number, such as 5,000.
            </p>
          )}
        </div>
      </div>
      <p className="sr" aria-live="polite">
        {running && (ready ? `${ready} of ${asked} answers ready` : `Asking ${asked} models`)}
      </p>

      <div className="stage">
        {task && (
          <div className={wholeTask ? "asked whole" : "asked"}>
            <User size={16} />
            <p>{task}</p>
            <button type="button" className="link" onClick={() => setWholeTask((w) => !w)} aria-expanded={wholeTask}>
              {wholeTask ? "Show less" : "Show task"}
            </button>
          </div>
        )}
        {example && run && !pending && (
          <p className={wholeTask ? "origin whole" : "origin"}>
            <span className="chip">Example</span>
            <span>
              Saved on {longDate(example.date)}, not a new request.
              <span className="more-origin">
                {" "}
                Input tokens are estimated from the length of the text.
                {example.benchmarkId && " It is from our benchmark, which also asked for a last line starting with ANSWER."}
              </span>
            </span>
          </p>
        )}
        {!showsResult && phone && <Suggestions />}
        {phone && (
          <div className="tabs" role="tablist" aria-label="Models" onKeyDown={tabKeys}>
            {saved.columns.map((s) => (
              <button key={s} type="button" role="tab" id={`tab-${s}`} aria-controls={`column-${s}`} aria-selected={s === shownTab} tabIndex={s === shownTab ? 0 : -1} onClick={() => setTab(s)}>
                <span>
                  {LABEL[s]}
                  {advice.size === s && <span className="dot" role="img" aria-label="recommended" />}
                </span>
                <small>{costs[s] !== undefined ? `${usd(costs[s] * (volume ?? 1))}${volume ? " a month" : ""}` : answers[s]?.problem ? "No answer" : answers[s] ? "No price" : pending ? (active.has(s) ? "Writing" : "Waiting") : tabPrice(s)}</small>
              </button>
            ))}
          </div>
        )}
        <div className={`columns n${asked}`} data-loaded={loaded}>
          {saved.columns.map((s) => (
            <Column
              key={s}
              size={s}
              model={answers[s]?.model ?? live.live?.models?.[s]}
              modelsKnown={live.live !== undefined}
              answer={answers[s]}
              state={answers[s] ? "answered" : pending ? (active.has(s) ? "writing" : "waiting") : !run ? "empty" : run.asked.includes(s) ? "stopped" : "not-asked"}
              elapsed={elapsed}
              cost={costs[s]}
              maxCost={maxCost}
              times={volume}
              verdict={verdicts[s]}
              check={desk.check}
              picked={advice.size === s}
              prices={saved.prices}
              shown={saved.columns}
              busy={running}
              phone={phone}
              active={s === shownTab}
              onVerdict={(ok) => change({ verdicts: { ...desk.verdicts, [s]: ok } })}
              onPrices={(prices) => setSaved((x) => ({ ...x, prices }))}
              onSize={(to) => setColumn(s, to)}
              onRemove={asked > 2 ? () => remove(s) : undefined}
            />
          ))}
        </div>
        {!blank && ready > 0 && <Decision answers={answers} advice={advice} costs={costs} times={volume} check={desk.check} onPrices={showPrices} />}
        {!showsResult && !phone && <Suggestions />}
      </div>

      <Composer
        field={field}
        task={desk.task}
        check={desk.check}
        running={running}
        hasResult={showsResult}
        off={off}
        problem={problem}
        failure={failure}
        info={info}
        quota={live.live?.ready ? live.quota : undefined}
        onTask={(t) => {
          change({ task: t });
          setFieldError(undefined);
        }}
        onCheck={(check) => change({ check })}
        onSubmit={submit}
        onStop={live.stop}
      />
    </div>
  );
}

/** Earlier comparisons of this tab, and the saved examples. */
function OpenMenu({ current, runs }: { current: string; runs: { id: string; title: string }[] }) {
  return (
    <M.Root modal={false}>
      <M.Trigger asChild>
        <button type="button" className="button" aria-label="Open a comparison">
          <FolderOpen size={16} /> <span className="wide">Open</span> <ChevronDown size={14} />
        </button>
      </M.Trigger>
      <M.Portal>
        <M.Content className="menu long" align="start" sideOffset={6} collisionPadding={8}>
          <M.Group>
            <M.Label>Your comparisons</M.Label>
            {runs.map((r) => (
              <M.Item key={r.id} asChild>
                <Link href={`/?run=${r.id}`} scroll={false} aria-current={r.id === current ? "true" : undefined}>
                  <span className="ellipsis">{r.title}</span>
                </Link>
              </M.Item>
            ))}
            {!runs.length && <p className="menu-empty">None in this browser tab yet.</p>}
          </M.Group>
          <M.Separator />
          <M.Group>
            <M.Label>Saved examples</M.Label>
            {EXAMPLES.map((x) => (
              <M.Item key={x.id} asChild>
                <Link href={`/?example=${x.id}`} scroll={false} aria-current={x.id === current ? "true" : undefined}>
                  <span className="ellipsis">{x.title}</span>
                </Link>
              </M.Item>
            ))}
          </M.Group>
        </M.Content>
      </M.Portal>
    </M.Root>
  );
}

function Suggestions() {
  return (
    <div className="suggest">
      <p>
        <Info size={16} /> Is a cheaper model good enough? Paste a typical task below, or open a saved example.
      </p>
      <ul>
        {EXAMPLES.map((x) => (
          <li key={x.id}>
            <Link href={`/?example=${x.id}`} scroll={false}>
              <strong>{x.title}</strong>
              <small>{firstLine(x.task)}</small>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
