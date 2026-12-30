# UX of the web app

**Who comes:** someone who pays for AI in a company and wonders whether the expensive model is needed.
**Their task:** decide, for one typical job, whether a cheaper model is good enough and what that saves.

The interface follows the kind of tool such people already know: a chat room with several models side
by side and a request log beside it. The first screen is the working tool.

## Steps

1. Paste one task into the box at the bottom, or open a saved example.
2. Press "Compare". Each column fills when its answer is ready.
3. Mark each answer "Good enough" or "Not enough".
4. The cheapest accepted column is marked "Recommended". The bar below names the saving at your volume.
5. "Results" lists every comparison and answer. Sort, filter, open, copy, download as CSV, delete.

## Structure and measurements

| Part | Measure |
|---|---|
| Top bar | 52 px. Name, Compare, Results, How it works, light or dark, More (source, privacy, other apps, author) |
| Toolbar | 48 px. New, Open (own comparisons and examples), title, Add model, Times a month |
| Task line | 38 px, one line, "Show task" opens it. Examples get a second line that says they are saved |
| Columns | 2 or 3 of equal width, 1 px line between. Head 56 px: size menu, price per million, settings, remove. Below 400 px column width the price takes its own line |
| Answer | 15/24 px, scrolls inside its column |
| Column foot | cost a month 22 px, 4 px bar, each time, tokens, time, two 36 px verdict buttons. Same height in every column, so the numbers line up |
| Prompt box | at most 1056 px wide, radius 16. Two lines or more in use, one line (46 px) when a result is on screen |
| Results | tabs 40 px, filters 32 px, table head 36 px, rows 40 px with 56 px bars. Details drawer 560 px |
| Controls | 32 px high, radius 8. Panels radius 12 |
| Type | Inter. 14/20 for the app, 13 in tables, 12 for labels, 15 for reading, 16 in fields on phones |
| Colour | one neutral scale and one green, as variables. Green marks the main action and the recommendation only. Red and amber are for problems, always with words |
| States | hover: grey fill. Selected: darker grey fill or green line. Focus: 2 px green ring. Disabled: half strength. Waiting: grey lines with real seconds |

**Tablet (768 to 1023):** the same three columns, narrower. **Phone (below 768):** the columns become
tabs with the price in the tab, everything between toolbar and prompt box scrolls as one, table rows
become blocks with a sort menu, the drawer is a full screen, controls are 40 to 44 px high.

## Words on the first screen

- "Is a cheaper model good enough? Paste a typical task below, or open a saved example."
- Box: "Paste one typical task, with the text it should work on". Button: "Compare".
- Under the box: "Your text goes to an AI service to create the answers. We do not store it. Do not enter
  personal or confidential data." with a link to Privacy.

## States

| State | What the visitor sees |
|---|---|
| Empty | Price, limit and source of each model, what the saved examples cost with it, six examples |
| Empty or too long text | A message above the box. The text is kept, the box has the focus |
| Running | "Comparing: 1 of 3 ready", grey lines and seconds per column, "Stop". Ready answers can be judged at once |
| Result | Focus moves to the title, unless the visitor is already judging or typing the next task |
| One model fails | Its column says so. The others stay usable |
| All fail | One message. The run is not counted and the last result stays |
| None accepted | "None of them is good enough for this task" and what to try |
| Price missing | "Price not set" with a button. No invented number |
| Model left out | "Medium was not asked in this comparison" |
| Stopped | Finished answers stay, the others say they were stopped |
| Limit reached or live off | One line above the box. Examples still open |
| Text changed after a run | "These answers belong to your earlier text" |
| Reload, Back | Everything comes back in this browser tab |
| No own results, nothing found | A short explanation and one button |
