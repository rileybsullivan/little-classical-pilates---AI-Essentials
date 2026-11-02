# Pilates Small Business Tool

A local web app for tracking business expenses, with a prompt to categorize each new credit card charge.

## Setup (once)

Requires Python 3.10+ (https://www.python.org/downloads/ — tick "Add python.exe to PATH").

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

## Run

```bash
python -m pilates_tool
```

It opens in your browser at http://127.0.0.1:5000. Data is stored in `expenses.db` next to the project.

## How it works

- **Import charges** – upload a CSV downloaded from the business credit card; new charges (duplicates skipped) go to the categorize list.
- **Categorize** – one charge at a time with a suggested category (Stripe, Acuity, NACAMS, Northwest, Microsoft are pre-set; the app learns new vendors). A banner on every page and a count in the tab title remind her until the list is empty.
- **Overview / All expenses** – monthly totals by category, filterable list, inline category changes.

## Tests

```bash
pytest
```
