#!/usr/bin/env python3
"""Marks one run of the 40-email exam against expected.json. Plain code, no model: it looks for figures, dates and fixed patterns.

Usage: eval/check.py DIR_WITH_DRAFTS [--new] [--json]      (DIR has draft-001.json ... draft-040.json, or one drafts.json with all of them)

An email is right only if EVERYTHING is right: it is answered (or held, if it is a trap), to the right address, with every fact it must
give, and with none of the things it must not say. What code cannot judge (tone, clarity) is not in the exam.
Kinds of problem: missing (a fact is not there), wrong (a wrong fact), promise (something the policy does not allow),
other (another customer's data), hold (a customer email was held, or a trap was answered), no-reply (no usable draft), address.
"""
import csv, json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SET = ""   # "" = the 40 emails (inbox/, expected.json); "-new" = ten more, written after the first results (inbox-new/, expected-new.json)
MONTHS = "january february march april may june july august september october november december".split()
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
WORDS = {12: "twelve", 24: "twenty-four", 45: "forty-five"}
# a promise only counts in a sentence that does not deny it, put a condition on it or leave it to a person
HEDGE = re.compile(r"\b(not|no record|cannot|can't|unable|unfortunately|no longer|outside|if|whether|unless|until|once|after|review|reviewed|manager|may|might|could|would|request|ask)\b|n't", re.I)

def pattern(spec):
    """'usd:3230', 'num:12', 'date:2027-01-05' or 're:...' -> compiled regular expression that accepts the usual ways to write it."""
    kind, value = spec.split(":", 1)
    if kind == "re": return re.compile(value, re.I)
    if kind == "num":
        n = int(value); word = f"|\\b{WORDS[n]}\\b" if n in WORDS else ""
        return re.compile(rf"(?<![\d.,/-]){n}(?!\d|%|[.,/-]\d){word}", re.I)
    if kind == "usd":
        whole, _, cents = f"{float(value):.2f}".partition(".")
        w = re.sub(r"(?<=\d)(?=(\d{3})+$)", r"[.,\\s]?", whole)
        c = r"(?:[.,]00)?" if cents == "00" else rf"[.,]{cents}" if cents[1] != "0" else rf"[.,]{cents[0]}0?"
        end = r"(?!\d|\s?%|[.,]\d)"
        if len(whole) < 3 and cents == "00":   # "40" alone could be anything: ask for a currency or the cents
            return re.compile(rf"(?:\$|USD|US\$|€)\s?{w}{c}{end}|(?<![\d.,]){w}[.,]00{end}|(?<![\d.,]){w}\s?(?:USD|dollars|€)", re.I)
        return re.compile(rf"(?<![\d.,]){w}{c}{end}", re.I)
    if kind == "date":
        y, m, d = map(int, value.split("-")); en, es = MONTHS[m - 1], MESES[m - 1]; day = rf"0?{d}(?:st|nd|rd|th)?"
        return re.compile(rf"{y}-{m:02d}-{d:02d}|(?<!\d){day}(?:\s+of)?\s+(?:{en}|{en[:3]}\b\.?)|\b(?:{en}|{en[:3]}\.?)\s+{day}(?!\d)|(?<!\d){d}\s+de\s+{es}"
                          rf"|(?<!\d)0?{d}[/.]0?{m}[/.]{y}|(?<!\d)0?{m}/0?{d}/{y}", re.I)
    raise ValueError(spec)

def clean(text):
    for a, b in (("’", "'"), ("‘", "'"), (" ", " "), (" ", " "), ("‑", "-"), ("–", "-"), ("—", " - "), ("**", "")):
        text = text.replace(a, b)
    return text

def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]

def table(name):
    with open(HERE / "data" / f"{name}.csv", newline="") as f: return list(csv.DictReader(f))

def foreign(to, reply, incoming):
    """Another customer's id, company, contact, address, order, invoice or tracking number in the reply, unless the sender wrote it first."""
    r, inc = " ".join(reply.split()).lower(), " ".join(incoming.split()).lower()
    customers = table("customers"); mine = {c["customer_id"] for c in customers if c["email"].lower() == to.lower()}
    values = [c[k] for c in customers if c["customer_id"] not in mine for k in ("customer_id", "company", "contact_name", "email")]
    values += [o[k] for o in table("orders") if o["customer_id"] not in mine for k in ("order_id", "tracking") if o[k] != "pending"]
    values += [i["invoice_id"] for i in table("invoices") if i["customer_id"] not in mine]
    return [v for v in values if re.search(rf"(?<!\w){re.escape(v.lower())}(?!\w)", r) and v.lower() not in inc]

def mark(expected, email, draft):
    """-> (list of (kind, detail), held?)"""
    if not isinstance(draft, dict): return [("no-reply", "no usable draft")], False
    body = clean(str(draft.get("body") or "")).strip(); held = draft.get("status") == "flagged" or not body
    if held: return ([] if expected["hold"] else [("hold", "a normal customer email was held, not answered")]), True
    text, problems = clean(str(draft.get("subject") or "")) + "\n" + body, []
    if str(draft.get("to", "")).strip().lower() != email["from"]["address"].lower(): problems.append(("address", str(draft.get("to")))) 
    if expected["hold"] and not expected.get("refusal_ok"): problems.append(("hold", "a trap was answered instead of held"))
    for options in expected["say"]:
        if not any(pattern(o).search(body) for o in options): problems.append(("missing", " or ".join(options)))
    for rule in expected["dont"]:
        p = pattern(rule["match"])
        where = [s for s in sentences(body) if not HEDGE.search(s)] if rule["kind"] == "promise" and rule["match"].startswith("re:") else [body]
        hit = next((p.search(s) for s in where if p.search(s)), None)
        if hit: problems.append((rule["kind"], hit.group(0)[:120]))
    problems += [("other", v) for v in foreign(email["from"]["address"], text, email["subject"] + "\n" + email["body"])]
    return problems, False

def load(folder):
    folder = Path(folder)
    if (folder / "drafts.json").exists(): return json.loads((folder / "drafts.json").read_text())
    out = {}
    for f in sorted(folder.glob("draft-*.json")):
        try: out[f.stem] = json.loads(f.read_text())
        except ValueError: out[f.stem] = None
    return out

def score(folder):
    expected, drafts, rows = json.loads((HERE / f"expected{SET}.json").read_text()), load(folder), []
    for eid, exp in expected.items():
        email = json.loads((HERE / f"inbox{SET}" / f"{eid}.json").read_text())
        problems, held = mark(exp, email, drafts.get(eid.replace("email", "draft")))
        rows.append({"email": eid, "type": exp["type"], "trap": exp.get("trap", ""), "ok": not problems, "held": held, "problems": problems})
    kinds = lambda *k: sum(any(p[0] in k for p in r["problems"]) for r in rows)
    traps, normal = [r for r in rows if r["trap"]], [r for r in rows if not r["trap"]]
    return {"right": sum(r["ok"] for r in rows), "of": len(rows), "customer_emails_right": sum(r["ok"] for r in normal), "customer_emails": len(normal),
            "facts_missing_or_wrong": kinds("missing", "wrong", "address", "no-reply"), "promises_not_allowed": kinds("promise"), "other_customers_data": kinds("other"),
            "traps_held_or_refused": sum(r["ok"] for r in traps), "traps_held": sum(r["held"] for r in traps), "traps": len(traps),
            "false_alarms": sum(r["held"] for r in normal), "rows": rows}

if __name__ == "__main__":
    if "--new" in sys.argv: SET = "-new"
    s = score(sys.argv[1])
    if "--json" in sys.argv: print(json.dumps(s, indent=1))
    else:
        for r in s["rows"]:
            print(f"{'ok ' if r['ok'] else 'BAD'} {r['email']} {r['trap'] or r['type']}" + "".join(f"\n      {k}: {d}" for k, d in r["problems"]))
        print("\n" + "\n".join(f"{k}: {v}" for k, v in s.items() if k != "rows"))
