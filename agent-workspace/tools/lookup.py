#!/usr/bin/env python3
"""Read-only lookups over the toy CSV data (runs inside the sandbox).

Usage:
  lookup.py customer <email|customer_id>
  lookup.py order <order_id>
  lookup.py stock <sku>
  lookup.py price <sku>
  lookup.py invoice <invoice_id>
  lookup.py policies
Prints JSON. Never writes anything.
"""
import csv, json, sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

def rows(name):
    with open(DATA / name, newline="") as f:
        return list(csv.DictReader(f))

def find(name, key, value):
    return [r for r in rows(name) if r[key].lower() == value.lower()]

def main(argv):
    if len(argv) < 2:
        print(__doc__); return 2
    cmd, arg = argv[1], (argv[2] if len(argv) > 2 else "")
    out = {}
    if cmd == "customer":
        key = "email" if "@" in arg else "customer_id"
        out = {"matches": find("customers.csv", key, arg)}
    elif cmd == "order":
        o = find("orders.csv", "order_id", arg)
        lines = find("order_lines.csv", "order_id", arg)
        total = round(sum(int(l["qty"]) * float(l["unit_price_usd"]) for l in lines), 2)
        out = {"order": o, "lines": lines, "computed_total_usd": total,
               "invoices": find("invoices.csv", "order_id", arg)}
    elif cmd == "stock":
        s = find("stock.csv", "sku", arg)
        for r in s:
            r["available"] = int(r["on_hand"]) - int(r["reserved"])
        out = {"stock": s}
    elif cmd == "price":
        out = {"product": find("products.csv", "sku", arg)}
    elif cmd == "invoice":
        out = {"invoice": find("invoices.csv", "invoice_id", arg)}
    elif cmd == "policies":
        print((DATA / "policies.md").read_text()); return 0
    else:
        print(__doc__); return 2
    print(json.dumps(out, indent=2))
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv))
