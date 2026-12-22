#!/usr/bin/env python3
"""Marks saved runs again with the current check.py and updates their result.json, without any model. Usage: eval/remark.py [--new] evidence/eval-20261222/*"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check  # noqa: E402

check.SET = "-new" if "--new" in sys.argv else ""
for d in [a for a in sys.argv[1:] if a != "--new"]:
    f = Path(d) / "result.json"; old = json.loads(f.read_text()); new = check.score(d)
    if "marked_first_as" not in old and old["right"] != new["right"]: new["marked_first_as"] = old["right"]
    f.write_text(json.dumps({**old, **new}, indent=1) + "\n")
    print(Path(d).name, f"{old['right']} -> {new['right']} of {new['of']}", [(r["email"], r["problems"]) for r in new["rows"] if not r["ok"]])
