import "@fontsource-variable/inter";
import type { Metadata, Viewport } from "next";
import { Providers, TopBar } from "@/components/top-bar";
import { SITE, THEME_KEY } from "@/lib/site";
import "./globals.css";

/** AWS Amplify answers in-app navigation to ready-made pages with a full page, so the browser reloads and loses unsaved work. */
export const dynamic = "force-dynamic";

const description = "Paste one typical task, compare the answers and the prices of a small, a medium and a large AI model, and see what the cheaper one would save.";
export const metadata: Metadata = {
  metadataBase: new URL(SITE),
  title: { default: "Is a cheaper AI model good enough? | LLM cost gateway", template: "%s | LLM cost gateway" },
  description,
  openGraph: { title: "Is a cheaper AI model good enough?", description, type: "website", siteName: "LLM cost gateway" },
  twitter: { card: "summary_large_image" },
};
export const viewport: Viewport = {
  colorScheme: "light dark",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#ffffff" },
    { media: "(prefers-color-scheme: dark)", color: "#0c0e0f" },
  ],
};

// Runs before the first paint, so a dark page never flashes white.
const theme = `try{var t=localStorage.getItem("${THEME_KEY}")}catch(e){}document.documentElement.dataset.theme=t==="dark"||t==="light"?t:matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="light" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: theme }} />
      </head>
      <body>
        <Providers>
          <a className="skip" href="#main">
            Skip to content
          </a>
          <TopBar />
          <main id="main" tabIndex={-1}>
            {children}
          </main>
        </Providers>
      </body>
    </html>
  );
}
