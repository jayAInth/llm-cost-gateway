import type { Metadata } from "next";
import { Doc } from "@/components/doc";

export const metadata: Metadata = { title: "Privacy", description: "What this app sends, what it keeps and what it does not." };

export default function Page() {
  return (
    <Doc
      title="Privacy"
      contents={[
        ["sent", "What is sent"],
        ["stored", "What we store"],
        ["browser", "What stays in your browser"],
        ["hosting", "Hosting"],
        ["contact", "Contact"],
      ]}
    >
        <h2 id="sent">What is sent</h2>
        <p>
          When you press "Compare", the text in the task field goes to our server and from there to an AI service, once for each model in the columns. The AI service is run by Groq (USA). Its own terms decide how long it keeps
          requests. Please do not enter personal or confidential data.
        </p>
        <p>Your verdicts, prices, monthly numbers, checks and tables are worked out in your browser and are not sent.</p>
        <h2 id="stored">What we store</h2>
        <p>The app does not store your text or the answers on a server, and it does not write them to a log.</p>
        <p>
          To limit free use, it counts comparisons per visitor and day. The counter is filed under a code made from your IP address and a secret. The code changes every day. The address itself is not saved with it. Old counters are marked for
          automatic deletion.
        </p>
        <h2 id="browser">What stays in your browser</h2>
        <p>Your text, the answers, your verdicts and your prices are kept in this browser tab (session storage) so that a reload does not lose them. They are gone when you close the tab, and you can delete single comparisons in Results. If you switch between light and dark, that choice is remembered in this browser (local storage). The app sets no cookies and does not track you.</p>
        <h2 id="hosting">Hosting</h2>
        <p>The site runs on Amazon Web Services, which processes technical data such as your IP address to deliver the page.</p>
        <h2 id="contact">Contact</h2>
        <p>Jayanth Balaji Uppu, <a href="mailto:j.uppu@yahoo.com">j.uppu@yahoo.com</a></p>
    </Doc>
  );
}
