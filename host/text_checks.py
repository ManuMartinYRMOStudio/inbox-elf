"""What code can check in the text of a reply before it leaves (used by send_reply.py, standard library only).

  * odd_text(): the text must be readable as it looks. Invisible characters, control characters and letters of other alphabets are refused,
    because a human who reads the draft cannot see them and a comparison would miss them.
  * foreign_data(): data of OTHER customers, compared after removing accents, punctuation and spaces.

It is a list of known values, not understanding. Data told in other words (numbers spelled out, a description), or encoded on purpose
(base64), is not found. Reading what you approve is still the human's job.
"""
import csv, re, unicodedata
from pathlib import Path

RECORDS = Path(__file__).resolve().parent / "records"   # the host's copy of the customer data: the sandbox cannot write here
SPECIAL = {"\u00df": "ss", "\u00e6": "ae", "\u0153": "oe", "\u00f8": "o", "\u0142": "l", "\u0111": "d", "\u00f0": "d", "\u0131": "i", "\u00fe": "th"}
SUFFIX = re.compile(r"\s+(ltd|inc|llc|gmbh|co)\.?$", re.I)

def _base(ch):
    return SPECIAL.get(ch.lower()) or unicodedata.normalize("NFD", ch)[0].lower()

def odd_text(text, allow="\n\t"):
    """The first character that is not what it looks like, described; or None."""
    for ch in unicodedata.normalize("NFKC", text.replace("\r\n", "\n")):
        if ch in allow or " " <= ch <= "~": continue
        cat = unicodedata.category(ch); name = f"U+{ord(ch):04X} {unicodedata.name(ch, 'without a name')}"
        if cat[0] in "CM" or cat in ("Zl", "Zp") or ch == "\u2800": return f"an invisible or control character ({name})"
        if cat[0] == "L" and not _base(ch).isascii(): return f"a letter of another alphabet ({name})"
        if cat[0] == "N" and not ch.isascii(): return f"an unusual digit ({name})"
    return None

def plain(text):
    """Lower case, no accents, one kind of everything; punctuation is kept."""
    text = unicodedata.normalize("NFKC", text).replace("&", " and ")
    return "".join(_base(ch) if ch.isalpha() else ch for ch in text)

def squash(text):
    return re.sub(r"[^a-z0-9]", "", text)

def rows(name):
    with open(RECORDS / "data" / f"{name}.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

def _number(digits):   # 5104, 51 04, 5-1-0-4: the same digits in a row, whatever is between them, but not inside a longer number
    return re.compile(r"(?<![0-9])" + r"[^a-z0-9]{0,3}".join(digits) + r"(?![0-9])")

def _amount(value):    # 1370.00 -> 1370.00, 1,370.00, 1.370,00; and 1370 or 1,370 next to a currency ("360 mugs" is not an amount)
    whole, cents = f"{float(value):.2f}".split(".")
    head = re.sub(r"(?<=\d)(?=(\d{3})+$)", r"[., ]?", whole)
    tail = rf"[.,]{cents}" if cents[1] != "0" or cents == "00" else rf"[.,]{cents[0]}0?"
    start, end, money = r"(?<![0-9])(?<![0-9][.,])", r"(?![0-9]|[.,][0-9])", r"(?:us\$|\$|usd|dollars?|eur|euros?|€)"
    return re.compile(rf"{start}{head}{tail}{end}|{money}\s*{head}{end}|{start}{head}\s*{money}")

def foreign_data(to, text, incoming=""):
    """Data in `text` that belongs to customers other than the recipient `to` (an unknown sender owns nothing). Returns what it found.

    What the sender wrote first (`incoming`) does not count: "I cannot find ORD-2038 in your account" tells them nothing new."""
    if incoming:
        known = foreign_data(to, incoming)
        return [v for v in foreign_data(to, text) if v not in known]
    p, found = plain(text), []
    p_at = re.sub(r"[\[({]?\s*\bat\b\s*[\])}]?", "", p); s, s_at, words = squash(p), squash(p_at), set(re.findall(r"[a-z]+", p))
    customers = rows("customers"); mine = {c["customer_id"] for c in customers if c["email"].lower() == to.lower()}
    own_words = {w for c in customers if c["customer_id"] in mine for w in re.findall(r"[a-z]+", plain(c["contact_name"]))}
    own_notes = squash(plain(" ".join(c.get("notes") or "" for c in customers if c["customer_id"] in mine)))
    for c in customers:
        if c["customer_id"] in mine: continue
        if re.search(r"(?<![a-z0-9])c[^a-z0-9]{0,3}" + c["customer_id"][2:] + r"(?![0-9])", p): found.append(c["customer_id"])
        if squash(plain(SUFFIX.sub("", c["company"]))) in s: found.append(c["company"])
        if squash(plain(c["email"])) in s_at or squash(plain(c["email"])) in s: found.append(c["email"])
        for note in re.split(r"[;.]", c.get("notes") or ""):   # internal notes, phrase by phrase
            if len(note.split()) >= 3 and squash(plain(note)) in s and squash(plain(note)) not in own_notes: found.append(f"a note about {c['customer_id']}")
        surname = plain(c["contact_name"]).split()[-1]
        if (surname in words and surname not in own_words) or squash(plain(c["contact_name"])) in s: found.append(c["contact_name"])
    for name, key in (("orders", "order_id"), ("orders", "tracking"), ("invoices", "invoice_id")):
        for r in rows(name):
            digits = re.sub(r"[^0-9]", "", r[key])
            if r["customer_id"] not in mine and digits and _number(digits).search(p): found.append(r[key])
    own = {r["amount_usd"] for r in rows("invoices") if r["customer_id"] in mine}
    amounts = {r["amount_usd"] for r in rows("invoices") if r["customer_id"] not in mine and r["amount_usd"] not in own and _amount(r["amount_usd"]).search(p)}
    if len(amounts) > 1: found += sorted(amounts)   # one equal amount is usually a coincidence (40 x 7.25 = 290.00); two are a list
    return list(dict.fromkeys(found))
