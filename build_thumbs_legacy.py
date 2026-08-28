#!/usr/bin/env python3
"""
build_thumbs_legacy.py — מוריד thumbnails עבור קבצים עם IDs ישנים (0B5-...)
שבהם endpoint הטאמנייל הרגיל לא עובד.

שיטה: files.get?fields=thumbnailLink עם Drive API v3 → הורד thumbnailLink
גיבוי: files.get?alt=media + Pillow resize (אם אין thumbnailLink)

הרצה:
    cd ~/projects/family-photos-dashboard
    python3 build_thumbs_legacy.py
"""

import json, re, time, sys, os, io
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import warnings; warnings.filterwarnings("ignore")

# ── auth ──────────────────────────────────────────────────────────────────────
with open(".streamlit/secrets.toml") as f:
    _raw = f.read()
SA_JSON = json.loads(
    re.search(r'GOOGLE_SERVICE_ACCOUNT_JSON\s*=\s*\'(.+?)\'$',
              _raw, re.DOTALL | re.MULTILINE).group(1)
)

from google.oauth2 import service_account
from google.auth.transport.requests import Request as _GReq
import requests as _req
from PIL import Image

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
_creds = service_account.Credentials.from_service_account_info(SA_JSON, scopes=SCOPES)
_creds.refresh(_GReq())

import threading
_tok_lock = threading.Lock()
_tok_time = [0.0]
_tok_val  = [_creds.token]

def get_token():
    with _tok_lock:
        if time.time() - _tok_time[0] > 3000:
            _creds.refresh(_GReq())
            _tok_val[0]  = _creds.token
            _tok_time[0] = time.time()
        return _tok_val[0]

# ── setup ──────────────────────────────────────────────────────────────────────
with open("static/index.json") as f:
    index = json.load(f)

THUMB_DIR = Path("static/thumbs")
THUMB_DIR.mkdir(parents=True, exist_ok=True)

files_dict = index["files"]
todo = [(fid, fd) for fid, fd in files_dict.items()
        if not (THUMB_DIR / f"{fid}.jpg").exists()]

print(f"סה״כ קבצים: {len(files_dict)}  |  חסרי thumbnail: {len(todo)}")
if not todo:
    print("הכל כבר קיים! ✓")
    sys.exit(0)

VID_MIME = {"video/mp4","video/quicktime","video/x-msvideo",
            "video/x-matroska","video/mpeg","video/3gpp",
            "audio/mpeg","audio/x-wav","audio/ogg"}

def make_video_thumb():
    """מייצר placeholder כהה עם משולש נגן"""
    img = Image.new("RGB", (240, 240), (30, 30, 30))
    from PIL import ImageDraw
    draw = ImageDraw.Draw(img)
    draw.polygon([(80, 70), (80, 170), (180, 120)], fill=(150, 150, 150))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=75)
    return buf.getvalue()

def save_resized(content, out_path):
    """פותח תמונה, מכווץ ל-240px, שומר"""
    img = Image.open(io.BytesIO(content))
    img.thumbnail((240, 240), Image.LANCZOS)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=75, optimize=True)
    out_path.write_bytes(buf.getvalue())

def is_jpeg(data):
    return len(data) >= 500 and data[:2] == b'\xff\xd8'

def download_one(file_id, fdata):
    out = THUMB_DIR / f"{file_id}.jpg"
    if out.exists():
        return "skip"

    mime = fdata.get("mime", "")
    tok = get_token()
    headers = {"Authorization": f"Bearer {tok}"}

    # אודיו/וידאו — placeholder
    if mime in VID_MIME:
        out.write_bytes(make_video_thumb())
        return "vid"

    # שלב 1: נסה endpoint הטאמנייל הרגיל
    try:
        url = f"https://drive.google.com/thumbnail?id={file_id}&sz=w400"
        r = _req.get(url, headers=headers, timeout=15)
        if r.status_code == 200 and is_jpeg(r.content):
            save_resized(r.content, out)
            return "thumb"
    except Exception:
        pass

    # שלב 2: Drive API v3 — בקש thumbnailLink
    try:
        api_url = f"https://www.googleapis.com/drive/v3/files/{file_id}"
        r = _req.get(api_url, params={"fields": "thumbnailLink,mimeType"},
                     headers=headers, timeout=10)
        if r.status_code == 200:
            data = r.json()
            thumb_link = data.get("thumbnailLink", "")
            if thumb_link:
                # החלף גודל thumbnail
                thumb_link = re.sub(r'=s\d+', '=s400', thumb_link)
                r2 = _req.get(thumb_link, headers=headers, timeout=15)
                if r2.status_code == 200 and is_jpeg(r2.content):
                    save_resized(r2.content, out)
                    return "thumblink"
    except Exception:
        pass

    # שלב 3: הורד את הקובץ המלא ועשה resize
    try:
        dl_url = f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media"
        r = _req.get(dl_url, headers=headers, timeout=30, stream=True)
        if r.status_code == 200:
            chunks = []
            for chunk in r.iter_content(chunk_size=65536):
                chunks.append(chunk)
                if sum(len(c) for c in chunks) > 15 * 1024 * 1024:
                    break  # מקסימום 15MB
            content = b''.join(chunks)
            if is_jpeg(content) or content[:8] == b'\x89PNG\r\n\x1a\n':
                save_resized(content, out)
                return "full"
    except Exception:
        pass

    return "err"


WORKERS = 8
done = ok = vid = skip = err = 0
t0 = time.time()

with ThreadPoolExecutor(max_workers=WORKERS) as ex:
    futs = {ex.submit(download_one, fid, fd): fid for fid, fd in todo}
    for fut in as_completed(futs):
        done += 1
        try:
            r = fut.result()
            if r in ("thumb","thumblink","full"): ok += 1
            elif r == "vid": vid += 1
            elif r == "skip": skip += 1
            else: err += 1
        except Exception:
            err += 1
        if done % 100 == 0 or done == len(todo):
            elapsed = time.time() - t0
            rate    = done / elapsed if elapsed else 1
            remain  = (len(todo) - done) / rate if rate else 0
            pct     = done * 100 // len(todo)
            print(f"  [{pct:3d}%] {done}/{len(todo)}  ✓{ok} vid:{vid} skip:{skip} err:{err}  "
                  f"~{remain:.0f}s נותר  ({rate:.1f}/s)", flush=True)

elapsed = time.time() - t0
total_n  = len(list(THUMB_DIR.glob("*.jpg")))
total_mb = sum(p.stat().st_size for p in THUMB_DIR.glob("*.jpg")) / 1024 / 1024
print(f"\n✓ הסתיים ב-{elapsed:.0f}s | {total_n} thumbnails | {total_mb:.1f} MB")
print(f"  ✓ images:{ok}  vid/audio:{vid}  skip:{skip}  err:{err}")
