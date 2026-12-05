#!/usr/bin/env python3
"""
export_people.py — מייצא לאתר רק שמות ורשימת תמונות לכל אדם (בלי נתונים ביומטריים).
  static/people.json  +  static/people/<id>.jpg (תמונת פנים קטנה)
להסתרת אדם מהאתר: faces/data/hidden_people.json  →  ["שם", ...]
"""
import hashlib, json
from collections import defaultdict
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
DATA, OUT = ROOT/"faces/data", ROOT/"static/people"
MIN_PHOTOS = 5

names = json.loads((DATA/"names.json").read_text())
faces = {f["id"]: f for f in json.loads((DATA/"faces.json").read_text())}
idx = json.loads((ROOT/"static/index.json").read_text())
hidden_p = DATA/"hidden_people.json"
hidden = set(json.loads(hidden_p.read_text())) if hidden_p.exists() else set()
excluded = set(names.get("excluded", []))

# תיקונים ידניים לפנים בודדות (faces/data/overrides.json) — גוברים על כל שיוך אחר
ov_p = DATA/"overrides.json"
overrides = json.loads(ov_p.read_text()) if ov_p.exists() else {}

per = defaultdict(list)
for fid, nm in {**names.get("auto_names", {}), **names["face_names"], **overrides}.items():
    f = faces.get(fid)
    if nm and nm != "__skip" and nm not in hidden and fid not in excluded and f and f["file"] in idx["files"]:
        per[nm].append(f)

def avatar_score(f):
    x1, y1, x2, y2 = f["bbox"]
    return (f["score"] > 0.78, min((x2-x1)*(y2-y1), 0.12), f["year"] or 0)

OUT.mkdir(exist_ok=True)
for old in OUT.glob("*.jpg"): old.unlink()
people = []
for nm, fl in per.items():
    files = sorted({f["file"] for f in fl})
    if len(files) < MIN_PHOTOS: continue
    pid = "p" + hashlib.md5(nm.encode()).hexdigest()[:8]
    recent = sorted(fl, key=lambda f: -(f["year"] or 0))[:max(40, len(fl)//4)]
    best = max(recent, key=avatar_score)
    im = Image.open(ROOT/f"faces/crops/{best['id']}.jpg").convert("RGB")
    s = min(im.size); im = im.crop(((im.width-s)//2, (im.height-s)//2, (im.width+s)//2, (im.height+s)//2))
    im.resize((112, 112)).save(OUT/f"{pid}.jpg", quality=85)
    people.append({"id": pid, "name": nm, "files": files})
people.sort(key=lambda p: -len(p["files"]))
(ROOT/"static/people.json").write_text(json.dumps({"people": people}, ensure_ascii=False, separators=(",", ":")))
print(f"{len(people)} אנשים → static/people.json ({(ROOT/'static/people.json').stat().st_size//1024} KB)")
