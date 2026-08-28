#!/usr/bin/env python3
"""
move_trips_to_family.py
מעביר את כל תתי-תיקיות הטיולים לשנה המתאימה ב"משפחה - לפי שנים",
מוסיף קידומת "טיול " אם חסרה, ומוחק את תיקיית "טיולים" הריקה.
"""

import json, re, time
from pathlib import Path

# ── credentials ──────────────────────────────────────────────────────────────
with open(".streamlit/secrets.toml") as f:
    _raw = f.read()

SA_JSON = json.loads(
    re.search(r'GOOGLE_SERVICE_ACCOUNT_JSON\s*=\s*\'(.+?)\'$',
              _raw, re.DOTALL | re.MULTILINE).group(1)
)

import warnings; warnings.filterwarnings("ignore")
from googleapiclient.discovery import build
from google.oauth2 import service_account

creds = service_account.Credentials.from_service_account_info(
    SA_JSON, scopes=["https://www.googleapis.com/auth/drive"])
svc = build("drive", "v3", credentials=creds, cache_discovery=False)

# ── IDs ───────────────────────────────────────────────────────────────────────
TRIPS_ROOT  = "10MKrsBkv9uAAJo3mjqizAa40srIAUaNc"
FAMILY_ROOT = "1Vq8sr-fAN_wfC58GA3Sq86GhrVLSnhKP"

FAMILY_YEARS = {
    "2001": "1gIlFLR_5R6Pf5ZwBQDL64r0URURJ5DC5",
    "2005": "1vupP799D3r61blMNq-qtgyi_adtHF1uC",
    "2007": "1T_A25H5ElRHTs1xePpaKqeBMOQnANpqf",
    "2008": "166hCzx7C4sfMK4-Ta4CmmGyaHDWnqejH",
    "2010": "1MROhB_HpeRmAV7yspuxGzY_pgnYO15IX",
    "2011": "1qNkWrOhBtvy664dc72_pDL6ZRmpum305",
    "2013": "133E9Xf6f3MpdLpxT0_LMjeuH4048AeAz",
    "2014": "1ug0Bbt1-Cz3IMPp0AvMY0xjFu8TNtRW7",
    "2015": "1qM1vSGij_QmEG8lGlpH7pz3qt2lMvDZp",  # נוצר
    "2016": "1TcO6lPI4o-W1euZaPf3XfqasxBr-ASY-",
    "2018": "1NK0i0PBWWNu6f4uxGnesh1GxcVTjudo7",  # נוצר
    # 2019 — ייוצר
    "2024": "11JAeqMKQB6zylZ_h7ubbCuf84nAawXQl",
    "2025": "12eo4ngdlXmPn9IrHoIoaE95W9AO2nuj8",
}

TRIP_YEARS = {
    "2001": "1nOLR-DgzCxNJDnZHAsZuS3Mya7mNJW3s",
    "2005": "1dhXhTnUlruzSOSWyouDxFkqJOUNeQz_X",
    "2007": "1bbnW2otoIGSs-TDYDJQdrh1xoMUlSmPR",
    "2008": "1Xpn4ubw3OT9MCNakk7KPgx6sxNWDqjVM",
    "2010": "1gf5xqfT2KrGyLnALYrGxCC1ZYVoTyRbJ",
    "2011": "1wMvcjwL0P0Dmm_k4cw7VNm9nxC0uzWQe",
    "2013": "1_3Yb4hEU2UnYZyEgmnztbJIirIlCGJLI",
    "2014": "1NYGSTxDtzOLwZ6sRXVRyo7zEYtepx2cC",
    "2015": "1MUbtlTMFMmHemP5HJVlXgygHPB_taDvT",
    "2016": "1rx6jdVe2VQVM0ECv5Vt_TJzNGWg1bK6J",
    "2018": "1oVz7FHMwJpW5hXWYi9-ZXs8w4JskKZIC",
    "2019": "1ZjARn4iSNHQVC3KvRbNjkPsXVoPf4-bt",
    "2024": "1INQf9CHEXpbB0c-IL82GwMR5yZtoYQox",
    "2025": "16XJv3pnaqQ1hmVdsR68hWrSNImLcfoHJ",
}

FOLDER_MIME = "application/vnd.google-apps.folder"

# ── helpers ───────────────────────────────────────────────────────────────────
def create_year_folder(year: str) -> str:
    """יצירת תיקיית שנה חדשה תחת FAMILY_ROOT, מחזיר את ה-ID."""
    meta = {
        "name": year,
        "mimeType": FOLDER_MIME,
        "parents": [FAMILY_ROOT],
    }
    f = svc.files().create(body=meta, fields="id").execute()
    print(f"  ✅ נוצרה תיקיית שנה {year} (id={f['id']})")
    return f["id"]

def list_subfolders(parent_id: str):
    """מחזיר רשימת (id, name) של תתי-תיקיות."""
    res = svc.files().list(
        q=f"'{parent_id}' in parents and mimeType='{FOLDER_MIME}' and trashed=false",
        fields="files(id,name)",
        pageSize=100,
    ).execute()
    return [(f["id"], f["name"]) for f in res.get("files", [])]

def rename_folder(fid: str, new_name: str):
    svc.files().update(fileId=fid, body={"name": new_name}).execute()

def move_folder(fid: str, new_parent: str, old_parent: str):
    svc.files().update(
        fileId=fid,
        addParents=new_parent,
        removeParents=old_parent,
        fields="id,parents",
    ).execute()

def delete_folder(fid: str):
    svc.files().delete(fileId=fid).execute()

# ── שלב 1: יצירת שנים חסרות ──────────────────────────────────────────────────
print("=== שלב 1: יצירת תיקיות שנה חסרות ===")
for year in ["2019"]:  # 2015 ו-2018 כבר נוצרו
    FAMILY_YEARS[year] = create_year_folder(year)
    time.sleep(2)

# ── שלב 2: העברת תתי-תיקיות + שינוי שם ──────────────────────────────────────
print("\n=== שלב 2: העברת תיקיות טיול ===")

for year, trip_year_id in TRIP_YEARS.items():
    family_year_id = FAMILY_YEARS[year]
    subfolders = list_subfolders(trip_year_id)

    if not subfolders:
        print(f"  {year}: אין תתי-תיקיות, דילוג")
        continue

    print(f"\n  {year} ({len(subfolders)} תיקיות):")
    for fid, name in subfolders:
        # בדוק אם "טיול" מופיע בשם
        if "טיול" not in name:
            new_name = "טיול " + name
            rename_folder(fid, new_name)
            print(f"    ✏️  שינוי שם: '{name}' → '{new_name}'")
            name = new_name
        else:
            print(f"    ✓  '{name}' (שם תקין)")

        # העבר לתיקיית השנה במשפחה
        move_folder(fid, family_year_id, trip_year_id)
        print(f"    📁 הועבר ל-{year} במשפחה")
        time.sleep(1.5)

# ── שלב 3: מחיקת תיקיות השנה הריקות מטיולים ─────────────────────────────────
print("\n=== שלב 3: מחיקת תיקיות שנה ריקות מ'טיולים' ===")
for year, trip_year_id in TRIP_YEARS.items():
    remaining = list_subfolders(trip_year_id)
    if not remaining:
        delete_folder(trip_year_id)
        print(f"  🗑️  נמחקה תיקיית {year} מטיולים")
    else:
        print(f"  ⚠️  {year} לא ריקה, נשארת: {[n for _, n in remaining]}")
    time.sleep(0.2)

# ── שלב 4: מחיקת תיקיית "טיולים" הראשית ─────────────────────────────────────
print("\n=== שלב 4: מחיקת תיקיית 'טיולים' ===")
remaining_root = list_subfolders(TRIPS_ROOT)
if not remaining_root:
    delete_folder(TRIPS_ROOT)
    print("  🗑️  תיקיית 'טיולים' נמחקה בהצלחה")
else:
    print(f"  ⚠️  'טיולים' לא ריקה, לא נמחקה: {[n for _, n in remaining_root]}")

print("\n✅ הסתיים!")
