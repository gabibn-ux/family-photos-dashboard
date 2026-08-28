#!/usr/bin/env python3
"""
share_files_public.py — מגדיר "כל מי שיש לו קישור יכול לצפות" על כל קובץ מדיה בדרייב.

מריץ:
    cd ~/projects/family-photos-dashboard
    python3 share_files_public.py

למה: שיתוף תיקייה לא מפיץ הרשאות לקבצים פנימיים לגישה ישירה לפי File ID.
"""

import json, os, re, sys, time
from pathlib import Path

# ── אתחול ───────────────────────────────────────────────────────────────────

with open(".streamlit/secrets.toml") as f:
    _raw = f.read()

ROOT_ID = re.search(r'DRIVE_ROOT_FOLDER_ID\s*=\s*"([^"]+)"', _raw).group(1)
SA_JSON = json.loads(
    re.search(r'GOOGLE_SERVICE_ACCOUNT_JSON\s*=\s*\'(.+?)\'$',
              _raw, re.DOTALL | re.MULTILINE).group(1)
)

import warnings; warnings.filterwarnings("ignore")
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from google.oauth2 import service_account

# drive.file scope לא מספיק — צריך drive scope מלא לניהול permissions
creds = service_account.Credentials.from_service_account_info(
    SA_JSON, scopes=["https://www.googleapis.com/auth/drive"])
svc = build("drive", "v3", credentials=creds, cache_discovery=False)

# ── טעינת index.json ─────────────────────────────────────────────────────────

IDX = json.loads(Path("static/index.json").read_text())
all_files = IDX.get("files", {})

print(f"סה\"כ קבצים ב-index: {len(all_files)}")

# ── הפצת הרשאות ─────────────────────────────────────────────────────────────

PERMISSION = {"role": "reader", "type": "anyone"}

ok = 0
skip = 0
err = 0
total = len(all_files)

for i, (fid, meta) in enumerate(all_files.items(), 1):
    if i % 200 == 0 or i == total:
        print(f"  {i}/{total}  ✓{ok}  ⏭{skip}  ✗{err}", flush=True)

    # בדיקה אם ההרשאה כבר קיימת
    try:
        perms = svc.permissions().list(fileId=fid, fields="permissions(type,role)").execute()
        already = any(
            p.get("type") == "anyone" and p.get("role") in ("reader", "writer", "owner")
            for p in perms.get("permissions", [])
        )
        if already:
            skip += 1
            continue
    except HttpError as e:
        if e.resp.status == 404:
            skip += 1
            continue
        # 403 = אין גישה לקובץ
        err += 1
        continue

    # הגדר הרשאה
    try:
        svc.permissions().create(
            fileId=fid,
            body=PERMISSION,
            fields="id",
            sendNotificationEmail=False,
        ).execute()
        ok += 1
        time.sleep(0.05)  # 20 req/sec — מתחת ל-rate limit
    except HttpError as e:
        err += 1
        if e.resp.status not in (403, 404):
            print(f"    שגיאה {e.resp.status} בקובץ {fid}: {e}", file=sys.stderr)

print(f"\nסיום: ✓{ok} עודכנו  ⏭{skip} כבר ציבוריים  ✗{err} שגיאות")
