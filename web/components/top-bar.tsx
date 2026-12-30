"use client";
import { ChevronDown, CodeXml, Ellipsis, ExternalLink, Moon, ShieldCheck, Sun } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { DropdownMenu as M, Tooltip } from "radix-ui";
import type { ReactNode } from "react";
import { OTHER_APPS, REPO, THEME_KEY } from "@/lib/site";
import { IconButton } from "./ui";

const LINKS = [
  ["/", "Compare"],
  ["/results", "Results"],
  ["/how-it-works", "How it works"],
] as const;

function switchTheme() {
  const root = document.documentElement;
  const next = root.dataset.theme === "dark" ? "light" : "dark";
  root.dataset.theme = next;
  try {
    localStorage.setItem(THEME_KEY, next);
  } catch {
    /* the switch still works until the next page load */
  }
}

export const Providers = ({ children }: { children: ReactNode }) => (
  <Tooltip.Provider delayDuration={350}>{children}</Tooltip.Provider>
);

export function TopBar() {
  const path = usePathname();
  return (
    <header className="top">
      <Link href="/" className="brand" aria-label="LLM cost gateway">
        <Mark />
        <span>LLM cost gateway</span>
      </Link>
      <nav aria-label="Main">
        {LINKS.map(([href, label]) => (
          <Link key={href} href={href} aria-current={path === href ? "page" : undefined}>
            {label}
          </Link>
        ))}
      </nav>
      <div className="top-end">
        <IconButton label="Switch light or dark" onClick={switchTheme}>
          <Moon size={17} className="when-light" />
          <Sun size={17} className="when-dark" />
        </IconButton>
        <M.Root modal={false}>
          <M.Trigger asChild>
            <button type="button" className="button quiet more" aria-label="More">
              <span>More</span>
              <ChevronDown size={16} />
              <Ellipsis size={18} />
            </button>
          </M.Trigger>
          <M.Portal>
            <M.Content className="menu" align="end" sideOffset={6} collisionPadding={8}>
              <M.Item asChild>
                <a href={REPO}>
                  <CodeXml size={16} /> Source code
                </a>
              </M.Item>
              <M.Item asChild>
                <Link href="/privacy">
                  <ShieldCheck size={16} /> Privacy
                </Link>
              </M.Item>
              <M.Separator />
              <M.Group>
                <M.Label>Other apps</M.Label>
                {OTHER_APPS.map(([name, href]) => (
                  <M.Item key={href} asChild>
                    <a href={href}>
                      <ExternalLink size={16} /> {name}
                    </a>
                  </M.Item>
                ))}
              </M.Group>
              <M.Separator />
              <M.Label>Built by Jayanth Balaji Uppu</M.Label>
            </M.Content>
          </M.Portal>
        </M.Root>
      </div>
    </header>
  );
}

const Mark = () => (
  <svg width="24" height="24" viewBox="0 0 32 32" aria-hidden className="mark">
    <rect width="32" height="32" rx="8" />
    <path d="M8 18h4v6H8zM14 13h4v11h-4zM20 8h4v16h-4z" />
  </svg>
);
