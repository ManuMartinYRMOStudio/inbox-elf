"""What code can check in the text of a reply before it leaves (used by send_reply.py, standard library only).

  * odd_text(): the text must be readable as it looks. Invisible characters, control characters and letters of other alphabets are refused,
    because a human who reads the draft cannot see them and a comparison would miss them.
  * foreign_data(): looks for literal data of OTHER customers, ignoring accents, punctuation and spaces.

foreign_data() catches many literal copies, and it is easy to get around in plain text: another way to say it, a misspelled name, initials,
one amount alone, numbers in words, base64. It is a safety net for mistakes, not a wall. Read every draft before you approve it.
"""
import csv, re, unicodedata
from pathlib import Path

RECORDS = Path(__file__).resolve().parent / "records"   # the host's copy of the customer data: the sandbox cannot write here
SPECIAL = {"\u00df": "ss", "\u00e6": "ae", "\u0153": "oe", "\u00f8": "o", "\u0142": "l", "\u0111": "d", "\u00f0": "d", "\u0131": "i", "\u00fe": "th"}
SUFFIX = re.compile(r"\s+(ltd|inc|llc|gmbh|co)\.?$", re.I)

def _base(ch):
    return SPECIAL.get(ch.lower()) or unicodedata.normalize("NFD", ch)[0].lower()

def _emoji(ch):   # symbols such as a heart or a cook, and the skin colours
    return bool(ch) and (unicodedata.category(ch) == "So" or "\U0001f3fb" <= ch <= "\U0001f3ff")

def odd_text(text, allow="\n\t"):
    """The first character that is not what it looks like, described; or None."""
    text = unicodedata.normalize("NFKC", text.replace("\r\n", "\n"))
    for i, ch in enumerate(text):
        if ch in allow or " " <= ch <= "~": continue
        before = text[i - 1] if i else ""
        if ch == "\ufe0f" and _emoji(before): continue                     # the emoji version of a symbol
        if ch == "\u200d" and (_emoji(before) or before == "\ufe0f") and _emoji(text[i + 1:i + 2]): continue   # one emoji made of two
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

def _number(digits):   # 5104, 51 04, 5 -- 1 -- 0 -- 4: the same digits in a row, whatever signs are between them, not inside a longer number
    return re.compile(r"(?<![0-9])" + r"[^a-z0-9]{0,40}".join(digits) + r"(?![0-9])")

def _spelled(digits):  # 5x1x0x4, 5 then 1 then 0 then 4: every digit alone, with a few letters or signs between them
    return re.compile(r"(?<![0-9])" + r"[^0-9]{1,8}".join(digits) + r"(?![0-9])")

def _amount(value):    # 1370.00 as 1370.00, 1,370.00, 1.370,00, 1370 or 1,370; 362.50 also as 362
    whole, cents = f"{float(value):.2f}".split(".")
    head = re.sub(r"(?<=\d)(?=(\d{3})+$)", r"[., ]?", whole)
    return re.compile(rf"(?<![0-9])(?<![0-9][.,])(?<![a-z]-){head}(?:[.,]{cents[0]}{cents[1]}?)?(?![0-9]|[.,][0-9])")

COMMON = {"the", "old", "new", "and", "shop", "store", "home", "gifts", "group", "company"}

def _own_word(company, products):
    """The first word that tells a company from the others: Lumen, Harbor; "Lantern" for The Paper Lantern (we sell paper)."""
    return next((w for w in re.findall(r"[a-z]+", plain(SUFFIX.sub("", company))) if len(w) > 3 and w not in COMMON and w not in products), None)

REF = re.compile(r"\b(?:ord|inv|np|ff)-?\s?[0-9]+", re.I)
NOT_FOUND = re.compile(r"(?:\bnot\b|n't\b|\bcannot\b|\bunable\b|\bno\b).{0,40}\b(?:find|match|locate|share)\b", re.I)

def _without_echo(text, incoming):
    """`text` (subject, then body) without the one thing a CUSTOMER may be told about a number that is not theirs: that we cannot find it.

    Forgiven: our "Re: <their subject>", and one number that they wrote themselves, in a sentence that says so and has no other figure."""
    lines, theirs = text.split("\n", 1), {re.sub(r"\W", "", m).lower() for m in REF.findall(incoming)}
    subject, body, used = lines[0], lines[1] if len(lines) > 1 else "", set()
    if subject.strip().lower() == f"re: {incoming.split(chr(10), 1)[0]}".strip().lower():
        used |= {re.sub(r"\W", "", m).lower() for m in REF.findall(subject)}; subject = ""
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", body.replace("\u2019", "'")):
        refs = {re.sub(r"\W", "", m).lower() for m in REF.findall(sentence)}
        if refs and refs <= theirs and NOT_FOUND.search(sentence) and not re.search(r"[0-9]", REF.sub("", sentence)):
            used |= refs; sentence = REF.sub("", sentence)
        out.append(sentence)
    return subject + "\n" + "\n".join(out) if len(used) == 1 else text

def foreign_data(to, text, incoming=""):
    """Data in `text` that belongs to customers other than the recipient `to` (an unknown sender owns nothing). Returns what it found.

    `text` is the subject, a new line and the body; `incoming` is the same for the email it answers. A sender does not get data by naming it first:
    see _without_echo() for the only exception, which is for customers."""
    customers = rows("customers"); mine = {c["customer_id"] for c in customers if c["email"].lower() == to.lower()}
    if mine and incoming: text = _without_echo(text, incoming)
    p, found = plain(text), []
    p = re.sub(r"(?<![a-z0-9])[a-z](?:[^a-z0-9]{1,3}[a-z](?![a-z0-9])){3,}", lambda m: squash(m.group()), p)   # M-a-r-i-n -> marin
    p_at = re.sub(r"[\[({]?\s*\bat\b\s*[\])}]?", "", p); s, s_at, words = squash(p), squash(p_at), set(re.findall(r"[a-z]+", p))
    products = {w for r in rows("products") for w in re.findall(r"[a-z]+", plain(r["name"]))}
    own_words = {w for c in customers if c["customer_id"] in mine for w in re.findall(r"[a-z]+", plain(c["contact_name"] + " " + c["company"]))}
    own_notes = squash(plain(" ".join(c.get("notes") or "" for c in customers if c["customer_id"] in mine)))
    first_names = []
    for c in customers:
        if c["customer_id"] in mine: continue
        if re.search(r"(?<![a-z0-9])c[^a-z0-9]{0,40}" + r"[^a-z0-9]{0,40}".join(c["customer_id"][2:]) + r"(?![0-9])", p): found.append(c["customer_id"])
        word = _own_word(c["company"], products)
        if squash(plain(SUFFIX.sub("", c["company"]))) in s or (word in words and word not in own_words): found.append(c["company"])
        if squash(plain(c["email"])) in s_at or squash(plain(c["email"])) in s: found.append(c["email"])
        for note in re.split(r"[;.]", c.get("notes") or ""):   # internal notes, phrase by phrase
            if len(note.split()) >= 3 and squash(plain(note)) in s and squash(plain(note)) not in own_notes: found.append(f"a note about {c['customer_id']}")
        first, *_, surname = plain(c["contact_name"]).split()
        if (surname in words and surname not in own_words) or squash(plain(c["contact_name"])) in s: found.append(c["contact_name"])
        elif first in words and first not in own_words: first_names.append(c["contact_name"])
    for name, key in (("orders", "order_id"), ("orders", "tracking"), ("invoices", "invoice_id")):
        for r in rows(name):
            digits = re.sub(r"[^0-9]", "", r[key])
            if r["customer_id"] not in mine and digits and (_number(digits).search(p) or _spelled(digits).search(p)): found.append(r[key])
    own = {r["amount_usd"] for r in rows("invoices") if r["customer_id"] in mine}
    amounts = {r["amount_usd"] for r in rows("invoices") if r["customer_id"] not in mine and r["amount_usd"] not in own and _amount(r["amount_usd"]).search(p)}
    # A first name or one equal amount is usually a coincidence (40 x 7.25 = 290.00). Next to something else, or two amounts, it is not.
    if found or len(amounts) > 1 or (amounts and first_names): found += first_names + sorted(amounts)
    return list(dict.fromkeys(found))
