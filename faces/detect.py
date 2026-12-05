#!/usr/bin/env python3
"""
detect.py — מזהה פנים בתמונות שב-faces/cache ושומר:
  faces/data/faces.json   — לכל פנים: קובץ, מיקום, ביטחון, שנה
  faces/data/emb.npy      — וקטור פנים (512) לכל פנים — נשאר מקומי בלבד
  faces/crops/<id>.jpg    — חיתוך פנים קטן לדף מתן השמות
ממשיך מאיפה שעצר (מדלג על תמונות שכבר עובדו).
"""
import json, re, sys, time
from pathlib import Path
import numpy as np, cv2
from insightface.app import FaceAnalysis

ROOT = Path(__file__).resolve().parent.parent
CACHE, DATA, CROPS = ROOT/"faces/cache", ROOT/"faces/data", ROOT/"faces/crops"
DATA.mkdir(exist_ok=True); CROPS.mkdir(exist_ok=True)

MIN_SCORE = 0.6      # ביטחון מינימלי שזה פנים
MIN_SIZE = 40        # רוחב פנים מינימלי בפיקסלים (בתמונת 1600)

idx = json.loads((ROOT/"static/index.json").read_text())
F, FILES = idx["folders"], idx["files"]

def year_of(fid):
    p = FILES[fid]["parent"]
    while p:
        m = re.search(r"(19|20)\d\d", F[p]["name"])
        if m: return int(m.group(0))
        p = F[p]["parent"]
    return None

meta_p, emb_p, done_p = DATA/"faces.json", DATA/"emb.npy", DATA/"processed.json"
faces = json.loads(meta_p.read_text()) if meta_p.exists() else []
embs = list(np.load(emb_p)) if emb_p.exists() else []
processed = set(json.loads(done_p.read_text())) if done_p.exists() else set()

app = FaceAnalysis(name="buffalo_l", allowed_modules=["detection", "recognition"],
                   providers=["CPUExecutionProvider"])
app.prepare(ctx_id=-1, det_size=(640, 640))

todo = [p for p in sorted(CACHE.glob("*.jpg")) if p.stem in FILES and p.stem not in processed]
print(f"לעיבוד: {len(todo)}")
t0 = time.time()

def save():
    meta_p.write_text(json.dumps(faces, ensure_ascii=False))
    np.save(emb_p, np.array(embs, dtype=np.float32).reshape(-1, 512))
    done_p.write_text(json.dumps(sorted(processed)))

for i, p in enumerate(todo, 1):
    img = cv2.imread(str(p))
    if img is not None:
        h, w = img.shape[:2]
        for k, f in enumerate(app.get(img)):
            x1, y1, x2, y2 = f.bbox
            if f.det_score < MIN_SCORE or (x2 - x1) < MIN_SIZE:
                continue
            fid_face = f"{p.stem}_{k}"
            m = 0.35 * (x2 - x1)
            c = img[max(0, int(y1-m)):min(h, int(y2+m)), max(0, int(x1-m)):min(w, int(x2+m))]
            if c.size:
                cv2.imwrite(str(CROPS/f"{fid_face}.jpg"), cv2.resize(c, (128, int(128*c.shape[0]/c.shape[1]))),
                            [cv2.IMWRITE_JPEG_QUALITY, 85])
            faces.append({"id": fid_face, "file": p.stem, "year": year_of(p.stem),
                          "score": round(float(f.det_score), 3),
                          "bbox": [round(float(x1)/w, 4), round(float(y1)/h, 4),
                                   round(float(x2)/w, 4), round(float(y2)/h, 4)]})
            embs.append(f.normed_embedding.astype(np.float32))
    processed.add(p.stem)
    if i % 50 == 0 or i == len(todo):
        save()
        print(f"  {i}/{len(todo)}  פנים: {len(faces)}  ({time.time()-t0:.0f}s)", flush=True)
print("סיום")
