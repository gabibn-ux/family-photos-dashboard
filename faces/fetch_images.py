#!/usr/bin/env python3
"""
fetch_images.py — מוריד גרסת 1600px של תמונות מתיקיות נבחרות לזיהוי פנים.
התמונות נשמרות ב-faces/cache/ (לא עולה ל-GitHub).

הרצה (מתיקיית הפרויקט):
    faces/.venv/bin/python faces/fetch_images.py "משפחה - לפי שנים/2005" "משפחה - לפי שנים/2024"
    faces/.venv/bin/python faces/fetch_images.py --all
"""
import json, re, sys, time, threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import io, requests
from PIL import Image, ImageOps
from google.oauth2 import service_account
from google.auth.transport.requests import Request

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "faces" / "cache"
CACHE.mkdir(parents=True, exist_ok=True)

raw = (ROOT / ".streamlit/secrets.toml").read_text()
sa = json.loads(re.search(r"GOOGLE_SERVICE_ACCOUNT_JSON\s*=\s*'(.+?)'$", raw, re.S | re.M).group(1))
creds = service_account.Credentials.from_service_account_info(
    sa, scopes=["https://www.googleapis.com/auth/drive.readonly"])
creds.refresh(Request())
_lock = threading.Lock()
_t = [time.time()]

def token():
    with _lock:
        if time.time() - _t[0] > 3000:
            creds.refresh(Request()); _t[0] = time.time()
        return creds.token

idx = json.loads((ROOT / "static/index.json").read_text())
F, FILES = idx["folders"], idx["files"]

def path_of(fid):
    parts = []
    while fid and F[fid]["parent"]:
        parts.append(F[fid]["name"]); fid = F[fid]["parent"]
    return "/".join(reversed(parts))

def images_under(fid):
    out = [f for f in F[fid]["files"] if FILES[f]["mime"].startswith("image/")]
    for c in F[fid]["folders"]:
        out += images_under(c)
    return out

args = sys.argv[1:]
if args == ["--all"]:
    targets = images_under(idx["root"])
else:
    by_path = {path_of(fid): fid for fid in F}
    targets = []
    for a in args:
        if a not in by_path:
            sys.exit(f"תיקייה לא נמצאה: {a}")
        targets += images_under(by_path[a])

todo = [f for f in targets if not (CACHE / f"{f}.jpg").exists()]
print(f"תמונות: {len(targets)} | להורדה: {len(todo)}")

def get(fid):
    for attempt in range(4):
        try:
            r = requests.get(f"https://drive.google.com/thumbnail?id={fid}&sz=w1600",
                             headers={"Authorization": f"Bearer {token()}"}, timeout=30)
            if r.ok and r.headers.get("content-type", "").startswith("image"):
                (CACHE / f"{fid}.jpg").write_bytes(r.content)
                return True
            # גיבוי: הורדת המקור דרך ה-API והקטנה מקומית
            r = requests.get(f"https://www.googleapis.com/drive/v3/files/{fid}?alt=media",
                             headers={"Authorization": f"Bearer {token()}"}, timeout=60)
            if r.ok:
                im = Image.open(io.BytesIO(r.content)); im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((1600, 1600)); im.save(CACHE / f"{fid}.jpg", quality=88)
                return True
        except requests.RequestException:
            pass
        time.sleep(1 + attempt * 2)
    return False

ok = bad = 0
with ThreadPoolExecutor(8) as ex:
    for i, fut in enumerate(as_completed([ex.submit(get, f) for f in todo]), 1):
        ok += fut.result(); bad += not fut.result()
        if i % 100 == 0 or i == len(todo):
            print(f"  {i}/{len(todo)}  ✓{ok} ✗{bad}", flush=True)

(ROOT / "faces" / "targets.json").write_text(json.dumps(targets))
print("סיום")
