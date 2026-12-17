# Finance Tracker

**All your accounts in one place, built from the PDF statements your bank already gives you.**

Most budgeting apps want a CSV export or your bank password. My banks only give PDF
statements, so I built a tracker that reads the PDFs directly. It checks every
statement against the totals the bank printed on it, and turns checking, savings,
investment and credit card statements into one dashboard: net worth, spending,
budgets, savings goals, debt payoff, recurring bills and year-over-year comparisons.
It runs entirely on your own computer.

[![tests](https://github.com/YOUR-USERNAME/finance-tracker/actions/workflows/tests.yml/badge.svg)](https://github.com/YOUR-USERNAME/finance-tracker/actions/workflows/tests.yml)
&nbsp;**[Live demo](https://YOUR-APP.streamlit.app)** (made-up data)

![Overview](docs/screenshots/overview.png)

## Features

| | |
|---|---|
| **PDF import with verification** | Reads statements from five institutions (six account types). Each statement is checked: the transactions read from the PDF must add up exactly to the totals and closing balance printed on it, so nothing is silently missed. Re-importing a statement is safe because duplicates are recognized. |
| **Automatic categories** | Rules sort transactions into categories (Groceries, Dining, Utilities, …). Fix one by hand and it stays fixed; add an "always categorize X as Y" rule from the app. |
| **Transfer matching** | Money moving between your own accounts, and credit card payments, are paired up and left out of spending, so nothing is counted twice. |
| **Net worth over time** | Every account's balance, with credit cards and margin loans counted as money owed. |
| **Spending & year-over-year** | Spending by category and month. Compare this year with last year (or the same dates so far), or a month with the same month a year earlier. |
| **Budgets** | Monthly limits per category with progress, starting from your own averages. |
| **Savings goals** | A target amount and date. See what to set aside per month and week, whether you're on track, and when you'll get there. A goal can follow an account's balance automatically. |
| **Debt & credit** | Explains *why* a margin loan went up or down, estimates a payoff date you can try different payment amounts on, and shows credit card utilization, due dates and minimum payments. |
| **Recurring charges** | Finds bills and subscriptions, flags price changes and new subscriptions, and lists automatic transfers. |
| **Light & dark themes** | A "money green" look with a dark/light switch. Chart colors are checked to stay distinguishable for color-blind readers. |
| **One-click desktop app** | A setup script puts an icon on the desktop. It opens in the browser with no terminal window, and has a Quit button. |

| Spending | Compare years |
|---|---|
| ![Spending](docs/screenshots/spending.png) | ![Compare years](docs/screenshots/compare-years.png) |
| **Goals** | **Debt & credit** |
| ![Goals](docs/screenshots/goals.png) | ![Debt and credit](docs/screenshots/debt-and-credit.png) |
| **Recurring** | **Light mode** |
| ![Recurring](docs/screenshots/recurring.png) | ![Light mode](docs/screenshots/overview-light.png) |

*Screenshots use the built-in demo data. Every person, bank and amount in them is made up.*

## How it works

```
PDF statements ──► parser for that bank ──► check against the statement's own totals
                                                    │
                          SQLite database ◄─────────┘
                                │
          category rules ──► categorize ──► pair transfers between accounts
                                │
                      analysis (pandas) ──► Streamlit dashboard
```

- **Parsing** (`finance_tracker/parsers/`): one small parser per institution, built
  on `pdfplumber`. Bank PDFs are messy: one bank's text runs words together unless
  the character spacing is tuned, descriptions wrap onto a second line with the
  amount at the end, and dates have no year (it's worked out from the statement
  period, including periods that cross New Year's). Each parser returns the same
  standard shape: transactions plus the statement's own summary numbers.
- **Verification** (`pipeline.reconcile`): money in, money out and opening + activity =
  closing must match the statement exactly. Amounts are handled as `Decimal` and
  stored as whole cents, so totals never drift.
- **Categorization** (`categorize.py`): regex rules in a CSV file, checked in order,
  with an optional exact-amount match (useful when two automatic payments share a
  description). Your own rules in `my_rules.csv` come first and never leave your
  computer.
- **Transfer matching**: an outgoing transfer is paired with an incoming one of the
  same amount, in a different account, within a few days, at the institution the
  rule names.
- **Analysis** (`analysis.py`): plain functions on DataFrames: net worth history
  (only plotting dates where every account has a known balance), budget status,
  loan amortization, recurring-charge detection and period comparisons. They're
  unit tested separately from the UI.
- **Dashboard** (`app.py`, `dashboard/`): Streamlit multipage app with Altair charts.

## Try it

**Requirements:** Python 3.10 or newer.

```bash
git clone https://github.com/YOUR-USERNAME/finance-tracker.git
cd finance-tracker
pip install -r requirements.txt

python launch.py --demo     # demo with made-up data
python launch.py            # your own data: import PDFs on the Import page
```

Or, on Windows, double-click `setup_windows.bat` (Mac: `setup_mac.command`). It
installs everything and puts a **Finance Tracker** icon on your desktop.

### Supported statements

Huntington (checking, savings) · M1 (high-yield savings, brokerage with margin) ·
Betterment (Cash Reserve, Roth IRA) · Capital One (credit card) · Self (credit card)

Adding a bank means writing one parser with a `detect()` and a `parse()` function
and listing it in `finance_tracker/parsers/__init__.py`.

## Privacy by design

- Runs on your own computer. Started from the launcher or desktop icon, it only
  listens on `localhost`, and nothing is sent anywhere.
- Only the last four digits of account numbers are read from statements.
- Your database, statements and personal rules are in `.gitignore`, so they can't
  be committed by accident.
- The public demo uses generated data, gives each visitor a private copy, and has
  importing turned off.

## Tests

```bash
pip install pytest
python -m pytest
```

The tests cover the math (payoff schedules, year-over-year comparisons, leap years,
recurring-charge detection and goal plans). They also build the demo data and check
that every statement adds up, and open every dashboard page to make sure it
renders. GitHub Actions runs them on every push.

## Host the demo for free

1. Push this repository to GitHub.
2. Go to [share.streamlit.io](https://share.streamlit.io), sign in with GitHub, and
   click **Create app**. Pick this repository, branch `main`, and main file `app.py`.
3. Under **Advanced settings → Secrets**, add:
   ```toml
   FINANCE_TRACKER_DEMO = "1"
   ```
4. Deploy. The app runs in demo mode, so visitors only ever see made-up data.

## Project layout

```
app.py                  dashboard entry point (navigation, theme, demo switch)
dashboard/              one module per page, plus theme and chart helpers
finance_tracker/
  parsers/              one PDF parser per institution
  pipeline.py           import → verify → store → categorize
  categorize.py         rules and transfer matching
  analysis.py           the math behind every page
  store.py              SQLite storage
  demo.py               demo data generator
rules.csv               starter category rules (my_rules.example.csv shows your own)
launch.py               starts the app in the background and opens the browser
tests/                  unit tests, demo-data checks, page smoke tests
```

## Built with

Python · pdfplumber · pandas · SQLite · Streamlit · Altair · pytest · GitHub Actions

## License

MIT
