# Project Log: Bookkeeping & Tax Prep Tool

A running record of what we decided, built, and learned. Claude reads this file at the start of a conversation and adds a dated entry at the end of each one.

**What the project is:** a local web app that Riley built, with Claude's help, for a school project in AI Essentials. It helps Riley's fiancée Katie, owner of little classical studio (a Pilates studio and Virginia LLC), track expenses and revenue and prepare her Schedule C. Katie's tools include Stripe (payments), Acuity (scheduling), Outlook (email), NACAMS (insurance), and Northwest Registered Agent.

**Sources:** git history, the README and roadmap, and every message Riley typed across all conversations in this project (352 messages, Nov 1 to Dec 6, 2026). I did not re-read Claude's replies, so "why" notes below come from Riley's own words unless marked *(verify)*.

## Entry template

```
### YYYY-MM-DD: Topic
- **Goal:** what we set out to do
- **Decisions:** what Riley chose, and why
- **Built:** what changed in the tool
- **Problems and fixes:** what went wrong and how we solved it
- **Open questions:** what remains
```

## Timeline

### 2026-11-01 to 11-02: Starting the project
- **Goal:** build a centralized, friendly interface for Katie to track expenses, with a prompt that reminds her to categorize each business credit card charge.
- **Built:** the first expense tracker (Python and a browser interface). Riley styled it in dark green text on alternating sage and white stripes, with the title "little classical studio / Expense Tracker."
- **Problems and fixes:** the first CSV upload failed because the bank's columns were named differently ("Summary Amt"), so we taught the importer to recognize them. Imported charges showed as positive, so we added a Flip + / − button.
- **Decisions (all Riley's):**
  - The tool should learn from Riley's category choices and suggest categories, but Riley wants to see the grouped suggestions and approve them first.
  - Katie's own transfers into the business account appear in the CSV, so Riley asked for buttons to label a line as revenue, a deposit, or non-business and keep it out of expense totals.
  - Riley asked for deleting an import, so an updated CSV can replace an old one.
  - Riley added a year-to-date expense total and a tab to review and re-label revenue, deposits, and non-business items.
- **Sharing:** Riley put the project on GitHub so the professor could see work in progress, which also timestamps the history. Setup took many steps (a blocked account sign-up, installing Git, a missing `git` command, a 404 on the repository link) and ended with the professor added as a collaborator.
- **Course work:** Riley asked Claude for three project risks with remedies for an assignment.

### 2026-11-19 to 11-20: Roadmap, then tax and profit
- **Built:** `ROADMAP.md`, a ranked brainstorm of features, with the most helpful for Katie at the top. Claude suggested starting with income tracking, tax export, and backup.
- **Decisions:** Riley did not know what form Katie's accountant uses, and Katie had not filed business taxes yet, so we built around **Schedule C**. Each of Katie's own categories gets a tax-line field. The export shows her categories as the detail and the tax lines as the summary, in a CSV or PDF that Riley picks in the tool.
- **Decisions:** Riley replaced "set aside deposits" with revenue, so the tool can show monthly profit and loss, net income, and "how is the business actually doing."
- **Problems and fixes:** a PowerShell script-execution error blocked activating the virtual environment. Riley found one explanation of how amounts count (by size, not sign) confusing, so we simplified it.
- Riley paused the project until Dec 5.

### 2026-12-05 (early): PDF statement import
- **Goal:** read bank and credit card statement PDFs like CSVs, with no account numbers or other personal information.
- **Decisions:** the importer keeps only the date, description, and amount, and it does not keep the PDF. This protects Katie's privacy.
- **Problems and fixes:**
  - A Bank of America statement pulled in two daily ledger balances as charges. The first fix failed (even after Riley deleted and re-imported), so Riley had Claude undo the commit until the problem was solved. After a restart, it worked, and we skipped balance tables.
  - An Amex PDF showed "No text found." Claude found a way to read it, and the tool then flagged "duplicates." Those were real repeated charges, so Riley approved a fix that keeps them.
  - Riley asked for bulk marking of revenue and not-business items.
- **Workflow learned:** Riley learned what "commit," "working tree," and a "sensible message" mean, and installed the GitHub command-line tool to push.

### 2026-12-05 (day): Feature sprint across parallel conversations
Riley ran many conversations at once, and several used the same prompt in forked copies.
- **Receipts:** drag-and-drop or click to attach photos or PDFs to any expense, for audits and for remembering what a charge was. Riley **postponed phone upload** to save time, and asked for a warning before a delete removes receipts. Receipts also work on the Add Expense page.
- **Page copy:** Riley edited many headings and asked Claude to use **Oxford commas**.
- **Auto-categorize improvements:** a rule learned from a correction can apply to past charges (for example, "categorize all 14 past Stripe fees now").
- **Backup and restore:** Riley wanted a one-click export with dated copies because "the whole financial history lives in a single local file." Riley chose to build the restore feature and **postpone Google Drive**.
- **Overview redesign:** revenue, expenses, and profit by month in one row with a month dropdown, and year to date in another row with a year dropdown (2026 now, 2027 when it begins). Riley directed several rounds of layout tweaks and an undo of one of them.
- **Categorize and navigation:** Riley asked whether Review suggestions and Categorize worked best as separate tabs, then merged them (items the tool is unsure about on top, suggestions below). Riley set the final link order and renamed "All Expenses" to "Expense Log" and "Import Charges" to "Import Statements."
- **Undo:** Riley asked how undo differs from delete import, then specified one level, a confirmation page showing what will reverse, an expiry, and skipping rows Katie edited afterward. Riley wrote the exact result message and added the rule **"no passive voice anywhere in the tool,"** which Claude now saves as a project-wide rule.
- **Category explanations:** Riley's AI Essentials TA recommended showing why the tool suggests each category. Claude built it, and Riley asked to **keep the demo** for the project video.
- **Demos:** Riley asked for a saved demo of items needing review, and for all demos to share the same header.
- **Search:** a free-text box on every page, with amount, date, and status filters. Clearing the box (or backspacing it empty) returns Riley to the original page after a short delay.
- **Bulk recategorizing and longer undo:** Riley found the undo button "clunky," then chose **five entries and seven days** of history. Riley also asked for a pop-up (not a new page) for same-vendor matches, a Cancel button that truly changes nothing, an unticked "also suggest" box, and a hover list of the earlier actions that can be undone.

### 2026-12-06 (early): Manual entry, sales tax, mileage, and home studio
- **Manual entry:** Riley asked for use cases beyond cash, then chose separate reasons for cash, Venmo or Zelle, and a personal card or check. Riley **dropped "non-cash deduction"** because "her accountant will handle deduction," Katie's equipment is new, and she is unlikely to trade for services.
- **Duplicate merging:** Riley worried that hand-entered expenses would duplicate statement charges. Claude explained the import's own duplicate check, and Riley chose the merge option. A hand-entered expense and an imported charge match when the amounts are equal and the dates fall within 7 days. A merge keeps Katie's receipts and notes. Riley asked for a merge demo.
- **Sales tax decision:** Riley asked what a sales tax feature would do, and Riley concluded it does not apply, because Katie sells only teaching sessions and Virginia generally does not tax instruction. We fixed the roadmap.
- **Schedule C check:** Riley asked Claude to confirm the export works, and we added the missing income section.
- **Refund disclaimer:** Riley asked for a short awareness note: "Label a refund as "Not business," or leave it as an expense credit, so that your gross receipts stay accurate." Riley chose where it appears.
- **Mileage and home studio:** Riley supplied the IRS 76-cent rate for the second half of 2026 (the link was from the IRS site). Riley asked what the line 30 comment meant, then asked whether Katie's **rented apartment** changes anything. Riley also asked the tool to state whether rent is monthly or annual and to describe each method briefly. Riley corrected Claude when it mistook Katie's role: "Katie is the owner of little classical studio!"

### 2026-12-06 (late): Demo video
- **Goal:** a six-minute project video that shows the product as a user would see it, plus a back-end walkthrough (a rubric requirement).
- **Decisions (Riley's):**
  - 4:45 for the demo and 1:15 for the back end.
  - Auto-play the demo to keep Riley on time, and to fit on one screen next to the script.
  - Record each script section as a separate take and splice them later, to limit the cost of a mistake.
  - Cut seconds from any block except merge duplicates, mileage and home studio, and profit and loss with tax export.
  - Riley edited the script by hand and asked Claude to review each change.
- **Built:** an auto-playing tour with a prompter window. Riley asked for a countdown of 3 seconds (not 5), and a per-part timer bar that moves left to right directly over the line being read. Riley also asked for demos of the three back-end sections, built as read-only code pages.
- **Sanity check:** Riley has no coding background and worried about saying something incorrect, so Claude added a plain "how it fits together" sentence and fixed a test line in the back-end script. Riley confirmed the demo figures are fictional.
- **Renaming:** "Expense Tracker" no longer fit, so Riley proposed "Bookkeeping & Tax Prep Tool," and Claude updated the demos and docs.
- **Logging:** Riley asked how Claude can draw on every conversation for the paper. We created this log.

### 2026-12-06 (night): Written summary first draft
- **Goal:** a four to five page, double-spaced, 11-point Arial summary of the project for the AI Essentials final (five rubric areas: problem, AI fit, design, evaluation, deployment).
- **Decisions (Riley's):** list every feature added since the Nov 2 mid-quarter update, name the four TA recommendations, say Katie's real data built the tool while synthetic data fills the video, mention the dropped sales tax feature (Virginia does not tax private fitness instruction), and stress two pivots before the mid-quarter update.
- **Built:** `AI Essentials Final Project Summary v2.docx` (about 1,500 words; v2 lists all 11 requested features plus the 4 TA features as bullets, because v1 merged search and bulk edit and wrote the TA features as a paragraph). Comparison basis: Nov 2 commit `024b109` (7 pages, 15 tests, one CSV format) vs. now (17 routes, 94 tests).
- **Pivots (Riley's account):** (1) PitchBook due-diligence tool with Claude Code, dropped because Booth's PitchBook license blocks the Claude connector; (2) Spotify mix and categorizing tool for yoga classes, dropped because Spotify restricts developer data (no mix start/end times, only BPM) and a third-party labeler missed a third of the songs with no explanations; then Katie's tool. The draft now includes both.
- **Revisions:** Riley now works in `AI Essentials Final Project Summary v3.docx` (v2 and v4 deleted). Riley wrote the evaluation results (Katie's walkthrough, 30+ charges in under two minutes, database check, Schedule C match on every line, backup restore), a Section 6 with the Google Drive backup tradeoff and January upkeep plan, and dropped the client-data point because the tool collects none. Route count replaced by the test count (15 then, 94 now) because the grep counted only `@app.route` lines. Riley confirmed the page count is fine.
- **Final state:** Riley judged v3 ready to submit (Dec 6). Added the Bank of America design example, merged the tax-export bullets, used curly quotes and apostrophes throughout, and used "sensitive" consistently. Not verified by Claude: page count (Riley confirmed), "one-page" claim (removed), and Katie's walkthrough results (Riley's account).
- **Earlier open questions (now resolved except cost number):** whether to use "personal" or "sensitive" consistently in Sections 5 and 1, merge the two overlapping tax-export bullets, and quantify what the problem costs Katie today. The draft states that the finished tool uses no AI model at runtime (Claude built it), so Riley should confirm that framing. Page count is an estimate, not rendered.

### 2026-12-06 (late night): Failure exhibit ideas
- **Goal:** find up to three things that did not work, for a failure exhibit (what failed, what Riley tried, what Riley concluded).
- **Candidates offered:** (1) the Spotify mix tool (data restrictions, labeler missed a third of songs); (2) the PitchBook tool (license blocked the Claude connector); (3) the Bank of America PDF import (first fix failed, undo, restart worked).
- **Open questions:** which one Riley picks, and what Riley tried in the Spotify and PitchBook cases beyond what this log records.

### 2026-12-06 (follow-up): Exporting the PDF-import conversation
- **Goal:** export the "PDF bank statement parsing" conversation, likely as evidence for the write-up.
- **Open questions:** which format Riley wants, and whether to review the transcript for personal details before sharing it.

### 2026-12-06 (follow-up): Sales tax, Schedule C income, and refund notes
This entry adds detail to the sales tax and Schedule C items in the "early" entry above. The commit is `a6c836f`.
- **Goal:** find out what an earlier-recommended sales tax feature would do, then check whether the Schedule C export is complete.
- **Decisions (Riley's):**
  - Skip sales tax. Katie sells only sessions, and Virginia generally does not tax instruction. Claude advised a one-time confirmation with Virginia Tax or an accountant, and a revisit if she ever sells merchandise.
  - Riley asked Claude to confirm the Schedule C export exists, then to check whether income appears anywhere. Claude confirmed the export, found that it listed expenses only, and Riley approved adding an income section.
  - Riley shortened the refund note to: "Label a refund as Not business, or leave it as an expense credit, so that your gross receipts stay accurate." Riley chose where it appears, and agreed that Claude's reasoning (put it where Katie makes the choice and where numbers leave the app) excludes the Profit & Loss page.
- **Built:** the CSV and PDF export open with gross receipts (line 1), total expenses (line 28), and net profit (line 31). The tax page has a matching card. The refund note appears in the export note, the tax page, the categorize hint, and the Revenue and non-business items page. Two new tests bring the total to 84 passing. The roadmap now marks the tax export and income tracking as done, and records why sales tax is not needed. The README matches.
- **Problems and fixes:** the roadmap still listed the tax export as planned, so Claude fixed it. Claude found that revenue sums use the absolute value of each amount, so a refund labeled as revenue would add to income. Riley chose the disclaimer for now, and Claude offered a code fix as the better long-term answer.
- **Open questions:** whether to change revenue so refunds subtract from it (this would remove the need for the note), and whether Katie's accountant wants the Part I figures on the export. Claude did not look at the PDF layout by eye, because LibreOffice was unavailable to render it.
- **Export:** Riley asked Claude to export this conversation to Word. The file is `Conversation Export - Sales Tax and Schedule C.docx` in the project folder. It holds all 11 of Riley's messages and all 10 replies, with short bracketed notes in place of tool output. Riley should skim it for personal details before sharing.

### 2026-12-07: Hosting the tool for the professor

- The professor does not want to open the GitHub repository, so Riley asked how to send the tool. Claude explained that the Flask app cannot become a Claude artifact without a full rewrite, and listed a zip, an `.exe`, and a static mockup. The professor then suggested hosting the Flask app online.
- Claude added `wsgi.py`, `requirements.txt`, and `render.yaml` so the tool can run on Render's free tier. The hosted copy rebuilds made-up demo data on every start and never holds Katie's real `expenses.db`.

## Themes for the write-up

- **Riley directed; Claude built.** Nearly every feature began as Riley's request or question, and Riley made the key calls (postpone phone upload and Google Drive, drop non-cash deduction, skip sales tax, choose five undo entries and seven days).
- **Built for one real user.** Katie's needs shaped the roadmap, the tax approach (Schedule C), and the wording.
- **Privacy and safety.** Local-only data, no personal details from PDFs, daily backups, and restore that saves current data first.
- **Reversibility and trust.** Undo history, confirmation pages, warnings before deletes, and Cancel that truly cancels.
- **Deciding what not to build.** Sales tax, non-cash deduction, Google Drive backup (for now), and phone uploads (for now).
- **Learning as a non-coder.** Git, GitHub, committing, and pushing were new, and several fixes needed testing in the browser before they worked.
- **Plain, consistent language.** Active voice and Oxford commas apply to everything Katie sees.
- **Using Claude well.** Riley asked Claude to explain before building, checked claims ("Please confirm," "Please check that"), corrected errors, and used the TA's suggestion.

## Where each conversation lives

Titles, oldest first: Spotify-era "Pilates tool feature ideas" (started in another folder); Pilates Small Business Tool (Nov 1 start); Pilates business tool feature brainstorm; PDF bank statement parsing; Auto-categorize improvements feature; Receipt attachments for expenses; Expense database backup export; Overview page layout redesign; Undo button for imports/categorization; Category suggestion explanations; Items needing review demo; Header Reformatting; Free-text search across tool; Multi-select recategorizing capability; Manual expense entry use cases; Sales tax and Schedule C; Mileage and home-office tracking; Demo video script and feature sequence.
