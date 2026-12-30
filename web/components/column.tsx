"use client";
import { ArrowUpRight, Check as Tick, ChevronDown, CircleAlert, CircleCheck, Scissors, SlidersHorizontal, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { DropdownMenu as M } from "radix-ui";
import type { ReactNode } from "react";
import { type Check, runCheck } from "@/lib/checks";
import { costsOf, listed, parsePrice, type Prices, priceText, usd } from "@/lib/decide";
import { EXAMPLES, longDate } from "@/lib/examples";
import { type Answer, LABEL, MAX_OUTPUT_TOKENS, shortModel, SIZES, type Size } from "@/lib/sizes";
import { Bar, CopyButton, IconButton, Panel, Prose, seconds, SizeGlyph, Tip } from "./ui";

export type ColumnProps = {
  size: Size;
  /** The model behind this size: from the answer, else from the server. Undefined while unknown. */
  model?: string;
  modelsKnown: boolean;
  answer?: Answer;
  state: "empty" | "waiting" | "writing" | "stopped" | "not-asked" | "answered";
  elapsed: number;
  cost?: number;
  maxCost: number;
  times: number | null;
  verdict?: boolean;
  check: Check;
  picked: boolean;
  prices: Prices;
  shown: Size[];
  busy: boolean;
  phone: boolean;
  active: boolean;
  onVerdict: (ok: boolean) => void;
  onPrices: (p: Prices) => void;
  onSize: (to: Size) => void;
  onRemove?: () => void;
};

export function Column(p: ColumnProps) {
  const { size, model, answer: a, state, phone, active } = p;
  return (
    <div
      id={`column-${size}`}
      className={`column${p.picked ? " picked" : ""}${active ? " active" : ""}`}
      aria-labelledby={phone ? `tab-${size}` : `name-${size}`}
      role={phone ? "tabpanel" : "article"}
    >
      <header className="column-head">
        {phone ? <span className="model-name">{model ? shortModel(model) : LABEL[size]}</span> : <SizeMenu {...p} />}
        <PriceTag {...p} />
        {model && <Settings size={size} model={model} prices={p.prices} onPrices={p.onPrices} />}
        {p.onRemove && !phone && (
          <IconButton label={`Remove ${LABEL[size]}`} onClick={p.onRemove} disabled={p.busy}>
            <X size={16} />
          </IconButton>
        )}
      </header>
      {p.picked && (
        <p className="why">
          <CircleCheck size={16} /> <strong>Recommended</strong> <span>{p.cost === undefined ? "The smallest answer you accepted" : "The cheapest answer you accepted"}</span>
        </p>
      )}
      <div className="column-body" tabIndex={0} role="group" aria-label={`${LABEL[size]} answer`}>
        {state === "empty" && <Facts {...p} />}
        {state === "waiting" && <p className="wait">Waiting for its turn</p>}
        {state === "writing" && (
          <>
            <p className="wait">Writing the answer, {p.elapsed} s</p>
            <div className="skeleton" aria-hidden>
              <span />
              <span />
              <span />
              <span />
            </div>
          </>
        )}
        {state === "stopped" && <p className="wait">Stopped before this answer was ready.</p>}
        {state === "not-asked" && <p className="wait">{LABEL[size]} was not asked in this comparison. Press Compare to include it.</p>}
        {a?.problem && (
          <p className="note bad">
            <CircleAlert size={16} /> {a.problem}
          </p>
        )}
        {state === "answered" && a && !a.problem && (
          <>
            <p className="answer">
              <Prose text={a.text} />
            </p>
            {a.cut && (
              <p className="note warn">
                <Scissors size={16} /> Cut off here: the answer reached our length limit.
              </p>
            )}
            <CheckResult text={a.text} check={p.check} />
          </>
        )}
      </div>
      {state === "answered" && a && !a.problem && <Footer {...p} a={a} />}
    </div>
  );
}

function SizeMenu({ size, model, shown, busy, onSize }: ColumnProps) {
  return (
    <M.Root modal={false}>
      <M.Trigger asChild>
        <button type="button" className="size-button" disabled={busy}>
          <SizeGlyph size={size} />
          <span className="size-name">
            <strong id={`name-${size}`}>{LABEL[size]}</strong>
            <small>{model ? shortModel(model) : "Model"}</small>
          </span>
          <ChevronDown size={16} />
          <span className="sr">Choose the model for this column</span>
        </button>
      </M.Trigger>
      <M.Portal>
        <M.Content className="menu" align="start" sideOffset={6} collisionPadding={8}>
          <M.Label>Model in this column</M.Label>
          <M.RadioGroup value={size} onValueChange={(s) => onSize(s as Size)}>
            {SIZES.map((s) => (
              <M.RadioItem key={s} value={s}>
                <SizeGlyph size={s} /> {LABEL[s]}
                {s !== size && <small>{shown.includes(s) ? "Swap" : "Show"}</small>}
                <M.ItemIndicator>
                  <Tick size={16} />
                </M.ItemIndicator>
              </M.RadioItem>
            ))}
          </M.RadioGroup>
        </M.Content>
      </M.Portal>
    </M.Root>
  );
}

const amounts = (model: string, prices: Prices) => {
  const t = priceText(model, prices);
  return { input: parsePrice(t.input), output: parsePrice(t.output) };
};

function PriceTag({ model, modelsKnown, prices }: ColumnProps) {
  if (!model) return <span className="price-tag">{modelsKnown ? "Not connected" : <span className="skeleton-word" />}</span>;
  const { input, output } = amounts(model, prices);
  if (input === null || output === null) return <span className="price-tag">Price not set</span>;
  return (
    <Tip text="US dollars per million tokens, input and output">
      <span className="price-tag" tabIndex={0}>
        <b>{usd(input)}</b> in <b>{usd(output)}</b> out
      </span>
    </Tip>
  );
}

/** The two prices of one model, editable, with their source. */
function Settings({ size, model, prices, onPrices }: { size: Size; model: string; prices: Prices; onPrices: (p: Prices) => void }) {
  const text = priceText(model, prices);
  const known = listed(model);
  const own = prices[model] !== undefined;
  const missing = Object.values(amounts(model, prices)).includes(null);
  const label = `${missing ? "Set price" : "Price and limits"}: ${LABEL[size]}`;
  return (
    <Panel
      title={`${LABEL[size]}: price and limits`}
      trigger={
        <button type="button" className={missing ? "button needed" : "icon-button"} aria-label={label} title={label} data-price={missing ? "missing" : "set"}>
          {missing ? "Set price" : <SlidersHorizontal size={16} />}
        </button>
      }
    >
      <p className="muted model-id">{shortModel(model)}</p>
      <p className="muted">US dollars per million tokens, as on your provider's price list.</p>
      <div className="two">
        {(["input", "output"] as const).map((k) => {
          const bad = text[k].trim() !== "" && parsePrice(text[k]) === null;
          const id = `${size}-${k}`;
          return (
            <div key={k} className="field">
              <label htmlFor={id}>{k === "input" ? "Input price" : "Output price"}</label>
              <input
                id={id}
                inputMode="decimal"
                value={text[k]}
                placeholder="Not set"
                aria-invalid={bad}
                aria-describedby={bad ? `${id}-error` : undefined}
                onChange={(e) => onPrices({ ...prices, [model]: { ...text, [k]: e.target.value } })}
              />
              {bad && (
                <p id={`${id}-error`} className="error">
                  Enter a number, such as 0.50.
                </p>
              )}
            </div>
          );
        })}
      </div>
      <p className="muted">
        {own ? (
          <>
            Your price.{" "}
            <button
              type="button"
              className="link"
              onClick={() => {
                const { [model]: _, ...rest } = prices;
                onPrices(rest);
              }}
            >
              {known ? "Use the list price" : "Clear"}
            </button>
          </>
        ) : known ? (
          <>
            <a href={known.source}>List price</a>, read on {longDate(known.date)}.
          </>
        ) : (
          "We have no official price for this model. Enter yours."
        )}
      </p>
      <p className="muted">
        Fixed for every model: the same instruction and at most {MAX_OUTPUT_TOKENS.toLocaleString("en-US")} output tokens. <a href="/how-it-works#cost">How the cost is estimated</a>
      </p>
    </Panel>
  );
}

/** Before a run, a column shows what is known about its model. */
function Facts({ model, modelsKnown, size, prices, times }: ColumnProps): ReactNode {
  const wait = <span className="skeleton-word" />;
  const none = <span className="muted">Not set</span>;
  const { input, output } = model ? amounts(model, prices) : { input: null, output: null };
  const known = model ? listed(model) : undefined;
  const price = (n: number | null) => (!modelsKnown ? wait : n === null ? none : <><b>{usd(n)}</b> / M tokens</>);
  // Only when this very model wrote the saved answers; another model would need other token counts.
  const all = EXAMPLES.map((x) => ({ ...x, costs: costsOf(x.answers, prices) }));
  const samples = times === null ? [] : all.filter((x) => x.answers[size]?.model === model && x.costs[size] !== undefined);
  const most = Math.max(...all.flatMap((x) => Object.values(x.costs)));
  const rows: [string, ReactNode][] = [
    ["Input price", price(input)],
    ["Output price", price(output)],
    ["Longest answer", <><b>{MAX_OUTPUT_TOKENS.toLocaleString("en-US")}</b> tokens</>],
    ["Price source", !modelsKnown ? wait : model && prices[model] ? "Your entry" : known ? <a href={known.source}>List price <ArrowUpRight size={14} /></a> : none],
  ];
  return (
    <>
      <dl className="facts" aria-label={`About ${LABEL[size]}`}>
        {rows.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {samples.length > 0 && (
        <>
          <h2>Saved examples, {times?.toLocaleString("en-US")} times a month</h2>
          <dl>
            {samples.map((x) => (
              <div key={x.id} className="sample">
                <dt className="ellipsis">{x.title}</dt>
                <dd>
                  <Bar value={x.costs[size]} max={most} />
                  <b>{usd(x.costs[size]! * times!)}</b>
                </dd>
              </div>
            ))}
          </dl>
        </>
      )}
    </>
  );
}

function CheckResult({ text, check }: { text: string; check: Check }) {
  const failed = runCheck(text, check);
  if (!failed) return null;
  return failed.length ? (
    <p className="note bad">
      <CircleAlert size={16} /> Check failed: {failed.join(", ")}.
    </p>
  ) : (
    <p className="note good">
      <CircleCheck size={16} /> Check passed
    </p>
  );
}

function Footer({ a, size, cost, maxCost, times, verdict, picked, onVerdict }: ColumnProps & { a: Answer }) {
  return (
    <footer className="column-foot">
      <div className="cost">
        <p>
          {cost === undefined ? (
            <strong className="words">{a.outputTokens > 0 ? "Price not set" : "Cost unknown"}</strong>
          ) : times === null ? (
            <strong>{usd(cost)}</strong>
          ) : (
            <strong>{usd(cost * times)}</strong>
          )}
          {cost !== undefined && <span>{times === null ? " each time" : " a month"}</span>}
        </p>
        <CopyButton text={a.text} label={`Copy ${LABEL[size]} answer`} />
      </div>
      <Bar value={cost} max={maxCost} strong={picked} />
      <dl className="stats">
        <div>
          <dt>Each time</dt>
          <dd>{cost === undefined ? "Unknown" : usd(cost)}</dd>
        </div>
        <div>
          <dt>Tokens in, out</dt>
          <dd>{a.outputTokens > 0 ? `${a.inputTokens.toLocaleString("en-US")}, ${a.outputTokens.toLocaleString("en-US")}` : "Unknown"}</dd>
        </div>
        <div>
          <dt>Time</dt>
          <dd>{a.ms === undefined ? "Not recorded" : seconds(a.ms)}</dd>
        </div>
      </dl>
      <fieldset className="verdict">
        <legend className="sr">Would you accept the {LABEL[size]} answer?</legend>
        {[true, false].map((ok) => (
          <label key={String(ok)} className={ok ? "yes" : "no"}>
            <input type="radio" name={`verdict-${size}`} checked={verdict === ok} onChange={() => onVerdict(ok)} />
            <span>
              {ok ? <ThumbsUp size={16} /> : <ThumbsDown size={16} />} {ok ? "Good enough" : "Not enough"}
            </span>
          </label>
        ))}
      </fieldset>
    </footer>
  );
}
