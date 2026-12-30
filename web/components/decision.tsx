"use client";
import { CircleAlert, CircleCheck, CircleHelp, Table2 } from "lucide-react";
import Link from "next/link";
import { type Check, runCheck } from "@/lib/checks";
import { type Advice, type Costs, monthlySaving, usd } from "@/lib/decide";
import { type Answers, LABEL } from "@/lib/sizes";

type Props = { answers: Answers; advice: Advice; costs: Costs; times: number | null; check: Check; onPrices: () => void };

/** One bar under the columns: what to do next, or the recommendation and the saving. */
export function Decision(p: Props) {
  const { kind } = p.advice;
  const Icon = kind === "pick" ? CircleCheck : kind === "none" ? CircleAlert : CircleHelp;
  return (
    <section className={`decision ${kind}`} aria-labelledby="decision-title">
      <Icon size={20} />
      <div aria-live="polite" className="decision-text">
        <Words {...p} />
      </div>
      {kind !== "judge" && (
        <Link href="/results" className="button">
          <Table2 size={16} /> See in results
        </Link>
      )}
    </section>
  );
}

function Words({ answers, advice, costs, times, check, onPrices }: Props) {
  if (advice.kind === "judge")
    return (
      <>
        <h2 id="decision-title">Which answers would you accept?</h2>
        <p>Mark each one. The recommendation and the saving appear here.</p>
      </>
    );
  if (advice.kind === "none")
    return (
      <>
        <h2 id="decision-title">None of them is good enough for this task</h2>
        <p>Make the task more exact and compare again, for example with a sample of a good result. If that does not help, keep a person on it.</p>
      </>
    );
  const size = advice.size!;
  const cost = costs[size];
  const large = costs.large;
  const failed = runCheck(answers[size]!.text, check);
  return (
    <>
      <h2 id="decision-title">
        {LABEL[size]} is enough for this task
        {advice.saving !== undefined && advice.saving > 0 && times !== null && <strong className="saving">{usd(monthlySaving(costs, size, times)!)} less a month</strong>}
      </h2>
      <p>
        {advice.saving !== undefined && cost !== undefined && large !== undefined && times !== null ? (
          advice.saving > 0 ? (
            <>
              About {usd(cost * times)} instead of {usd(large * times)} with Large.
            </>
          ) : (
            "It is the cheapest answer you accepted, but it does not cost less than Large, because it needed much more text to get there."
          )
        ) : cost === undefined ? (
          <>
            It is the smallest one you accepted. The saving is unknown until the prices are set.{" "}
            <button type="button" className="link" onClick={onPrices}>
              Set prices
            </button>
          </>
        ) : size === "large" ? (
          <>{times !== null && <>It costs about {usd(cost * times)} a month. </>}You accepted no cheaper answer, so there is nothing to save here.</>
        ) : times !== null ? (
          <>It costs about {usd(cost * times)} a month. The saving is unknown because there is no cost for Large.</>
        ) : null}{" "}
        {advice.open.length > 0 && <>You have not judged {advice.open.map((s) => LABEL[s]).join(" and ")} yet. If it is good enough too, you save more. </>}
        <span className="muted">One answer each and estimated costs, so try a few more real tasks before you switch.</span>
      </p>
      {failed && failed.length > 0 && (
        <p className="note warn">
          <CircleAlert size={16} /> You accepted this answer although it fails your check.
        </p>
      )}
    </>
  );
}
