"""Import PDF statements from the command line (the dashboard does the same thing
from its Import tab).

    python import_statements.py statements/            # a folder of PDFs
    python import_statements.py a.pdf b.pdf             # specific files
    python import_statements.py statements/ --csv out/  # also export CSVs

Everything is saved in data/finance.db. Importing the same statement twice is
safe: it's recognized and skipped.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from finance_tracker import store
from finance_tracker.pipeline import DEFAULT_DB, import_pdfs


def export_csv(db_path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    con = store.connect(db_path)
    rows = con.execute("SELECT * FROM transactions ORDER BY date, institution, account").fetchall()
    with open(out_dir / "transactions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        cols = ["date", "institution", "account", "account_last4", "description", "amount",
                "category", "is_transfer", "transfer_match", "description_raw", "source_file", "txn_id"]
        w.writerow(cols)
        for r in rows:
            d = dict(r)
            d["amount"] = f"{r['amount_cents'] / 100:.2f}"
            w.writerow([d[c] for c in cols])
    con.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="PDF files or folders of PDFs")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--csv", help="also write transactions.csv to this folder")
    args = ap.parse_args(argv)

    pdfs = []
    for p in map(Path, args.inputs):
        pdfs += sorted(p.glob("*.pdf")) if p.is_dir() else [p]

    rep = import_pdfs(pdfs, args.db)
    for r in rep.results:
        print(f"  [{r.status:^16}] {r.institution:<11} {r.account:<32} …{r.last4}  "
              f"{r.period}  {r.transactions:>3} txns  {r.detail}")
    for f, msg in rep.errors:
        print(f"  [     ERROR      ] {f}: {msg}")
    print(f"\n  Added {rep.added} new transactions to {args.db}")
    if args.csv:
        export_csv(args.db, Path(args.csv))
        print(f"  Wrote {Path(args.csv) / 'transactions.csv'}")
    return 0 if not rep.errors and all(r.status != "MISMATCH" for r in rep.results) else 1


if __name__ == "__main__":
    sys.exit(main())
