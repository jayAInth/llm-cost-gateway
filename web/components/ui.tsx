"use client";
import { Check, Copy } from "lucide-react";
import { Popover as P, Tooltip as T } from "radix-ui";
import { type ComponentProps, type ReactNode, useState, useSyncExternalStore } from "react";
import { SIZES, type Size } from "@/lib/sizes";

export function Tip({ text, children }: { text: ReactNode; children: ReactNode }) {
  return (
    <T.Root>
      <T.Trigger asChild>{children}</T.Trigger>
      <T.Portal>
        <T.Content className="tip" sideOffset={6} collisionPadding={8}>
          {text}
        </T.Content>
      </T.Portal>
    </T.Root>
  );
}

/** A square button with an icon. Its label is read aloud and shown as a tooltip. */
export function IconButton({ label, className = "", ...rest }: { label: string } & ComponentProps<"button">) {
  return (
    <Tip text={label}>
      <button type="button" aria-label={label} className={`icon-button ${className}`} {...rest} />
    </Tip>
  );
}

export function Panel({ trigger, title, children, align = "end" }: { trigger: ReactNode; title: string; children: ReactNode; align?: "start" | "end" }) {
  return (
    <P.Root>
      <P.Trigger asChild>{trigger}</P.Trigger>
      <P.Portal>
        <P.Content className="panel" align={align} sideOffset={6} collisionPadding={12} aria-label={title}>
          <h2>{title}</h2>
          {children}
        </P.Content>
      </P.Portal>
    </P.Root>
  );
}

/** One, two or three filled bars. */
export function SizeGlyph({ size }: { size: Size }) {
  const filled = SIZES.indexOf(size);
  return (
    <span className="glyph" aria-hidden>
      <svg width="16" height="16" viewBox="0 0 16 16">
        {SIZES.map((s, i) => (
          <rect key={s} x={1.5 + i * 5} y={9 - i * 3.5} width="3" height={5 + i * 3.5} rx="1" className={i <= filled ? "full" : undefined} />
        ))}
      </svg>
    </span>
  );
}

/** A thin bar beside a number that is also written out. */
export function Bar({ value, max, strong }: { value?: number; max: number; strong?: boolean }) {
  return (
    <span className={strong ? "bar strong" : "bar"} aria-hidden>
      <span style={{ width: value === undefined || max <= 0 ? 0 : `max(3px, ${Math.min(100, (value / max) * 100)}%)` }} />
    </span>
  );
}

export function CopyButton({ text, label, children }: { text: string; label: string; children?: ReactNode }) {
  const [state, set] = useState<"" | "Copied" | "Could not copy">("");
  const copy = async () => {
    const ok = await navigator.clipboard.writeText(text).then(
      () => true,
      () => false,
    );
    set(ok ? "Copied" : "Could not copy");
    setTimeout(() => set(""), 2_000);
  };
  const icon = state === "Copied" ? <Check size={16} /> : <Copy size={16} />;
  return (
    <>
      {children ? (
        <button type="button" className="button" onClick={copy}>
          {icon} {state || children}
        </button>
      ) : (
        <IconButton label={state || label} onClick={copy}>
          {icon}
        </IconButton>
      )}
      <span className="sr" role="status">
        {state}
      </span>
    </>
  );
}

/** Text stays text. Only **bold**, which models write even when asked not to, becomes bold. */
export function Prose({ text }: { text: string }) {
  return <>{text.split(/\*\*([^*\n]+)\*\*/).map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part))}</>;
}

const PHONE = "(max-width: 767px)";
const listen = (f: () => void) => {
  const m = matchMedia(PHONE);
  m.addEventListener("change", f);
  return () => m.removeEventListener("change", f);
};
export const usePhone = () => useSyncExternalStore(listen, () => matchMedia(PHONE).matches, () => false);

export const seconds = (ms: number) => `${(ms / 1_000).toFixed(1)} s`;
