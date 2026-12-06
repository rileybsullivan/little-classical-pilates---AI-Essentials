# Demo: merging a hand-entered expense with its statement charge

This demo shows the story from Katie's side. She enters an expense by hand before the statement arrives, then imports the statement. The tool notices the overlap and offers to merge the two without losing her receipt or notes. It runs in about two minutes.

## Start the demo

Double-click `demo\start_merge_demo.bat`. The script rebuilds `demo\demo.db` every time, so the demo always starts in the same state, and it never touches your real `expenses.db`. A browser opens at the Expense Log.

To reset between takes, close the black window and double-click the file again.

## What the demo starts with

- **Reformer springs**, $40.00 on Nov 28. Katie entered it by hand, with a receipt photo, the note "For studio A reformer," and the category Supplies.
- **Parking for client visit**, $12.00 on Nov 30. Katie paid cash.
- Two older imported charges, so the log does not look empty.

The file `demo\sample_statement.csv` is the statement Katie imports. It holds four charges. Two match her hand entries by amount: `BALLET SUPPLY #4821` ($40.00) and `CITY PARKING GARAGE` ($12.00). The first is the same purchase as her springs. The second is not the cash parking.

## Filming script

| Step | On screen | Say |
|---|---|---|
| 1 | **Expense Log.** Point at the two hand-entered rows and their "Added by hand" lines. | "Katie bought reformer springs and entered them right away, with a photo of the receipt. She paid cash for parking the same week." |
| 2 | **Add Expense.** Open the page and expand "Reason(s) for manual entry" Do not submit. | "When she adds an expense by hand, she can tell the tool why. That helps with her bookkeeping later." |
| 3 | **Import Statements.** Choose `demo\sample_statement.csv`, then click **Import**. | "Now her card statement arrives. She imports it as usual." |
| 4 | **Is this the same purchase?** The page opens on its own with two pairs. | "The tool compares amounts and dates, not descriptions, because her words and the bank's rarely match. It found two possible matches." |
| 5 | **First pair** (springs). Click **Same purchase — merge**. | "These are the same purchase. One click merges them." |
| 6 | **Second pair** (parking). Click **Different purchases — keep both**. | "The parking charge only looks similar. She paid cash for one visit and the card paid for another. She keeps both." |
| 7 | **Expense Log.** Find the BALLET SUPPLY #4821 row. Point at the note, the receipt clip showing **Receipts (1)**, and the missing hand-entered copy. | "The statement charge now carries her receipt, her note, and her category. Nothing she typed is lost, and the expense counts once." |

## Points to mention

- A merge keeps the statement charge, so importing the same statement again never creates a duplicate.
- Katie's own description survives as a note (`Entered by hand as "Reformer springs"`).
- The tool treats dates within 7 days as a match, because cards often post a purchase a few days late.
- A merge has no Undo, so Katie confirms each pair herself. "Keep both" is always available.
