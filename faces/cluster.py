#!/usr/bin/env python3
"""
cluster.py — מקבץ את כל הפנים ומשייך אוטומטית לאנשים שכבר קיבלו שם.

1. קיבוץ בתוך כל תקופה (שנה; תיקיות בלי שנה — לפי תיקייה ראשית)
2. חיבור קבוצות בין תקופות (אותו אדם בשנים שונות) → "כרטיס"
3. לכל כרטיס: שם ידוע (מכיל פנים שכבר קיבלו שם) / הצעה (דומה לאדם מוכר) / חדש
4. פנים בודדות שדומות מאוד לאדם מוכר — מקבלות את שמו אוטומטית

קלט:  faces/data/faces.json, emb.npy, names.json (face_names = מקור האמת)
פלט:  faces/data/clusters.json
"""
import json
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
from sklearn.cluster import AgglomerativeClustering

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT/"faces/data"
DIST = 0.58          # מרחק מרבי בתוך קבוצה בתקופה
LINK = 0.50          # מרחק מרבי בין מרכזי קבוצות לחיבור בין תקופות
MIN_CLUSTER = 3
KNN_SIM, KNN_VOTES = 0.50, 3     # שיוך לאדם מוכר: דמיון ≥0.5 ול-3 מתוך 5 השכנים אותו שם
SINGLE_SIM = 0.55                # שיוך פנים בודדות (מחמיר יותר)

faces = json.loads((DATA/"faces.json").read_text())
E = np.load(DATA/"emb.npy"); assert len(faces) == len(E)
names = json.loads((DATA/"names.json").read_text()) if (DATA/"names.json").exists() else {}
face_names = names.get("face_names", {})
excluded = set(names.get("excluded", []))
idx = json.loads((ROOT/"static/index.json").read_text())
F, FILES = idx["folders"], idx["files"]

def top_folder(fid):
    p, chain = FILES[fid]["parent"], []
    while p and F[p]["parent"]:
        chain.append(F[p]["name"]); p = F[p]["parent"]
    return "/".join(reversed(chain))[:40] or "root"

def norm(v): return v / np.linalg.norm(v)

def agglo(X, d):
    if len(X) < 2: return np.zeros(len(X), int)
    return AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                   distance_threshold=d).fit_predict(X)

# ── 1. קיבוץ לפי תקופה ──
period = defaultdict(list)
for i, f in enumerate(faces):
    period[f["year"] or "?" + top_folder(f["file"])].append(i)

clusters, singles = [], []
for key, ids in period.items():
    lab = agglo(E[ids], DIST)
    g = defaultdict(list)
    for i, l in zip(ids, lab): g[l].append(i)
    for members in g.values():
        (clusters.append(members) if len(members) >= MIN_CLUSTER else singles.extend(members))

# ── 2. חיבור בין תקופות ──
cent = np.array([norm(E[m].mean(0)) for m in clusters])
link = agglo(cent, LINK)
cards = defaultdict(list)
for ci, l in enumerate(link): cards[l] += clusters[ci]

# ── מאגר פנים עם שם (לשיוך אוטומטי) ──
named_ids = [i for i, f in enumerate(faces) if face_names.get(f["id"]) not in (None, "__skip")]
NE = E[named_ids] if named_ids else np.zeros((0, 512))
NL = [face_names[faces[i]["id"]] for i in named_ids]

def knn_name(vec, sim_min):
    if not len(NE): return None, 0.0
    s = NE @ vec; top = np.argsort(-s)[:5]
    if s[top[0]] < sim_min: return None, float(s[top[0]])
    votes = Counter(NL[t] for t in top if s[t] >= sim_min - 0.05)
    nm, v = votes.most_common(1)[0]
    return (nm, float(s[top[0]])) if v >= KNN_VOTES else (None, float(s[top[0]]))

out = []
for members in cards.values():
    c = norm(E[members].mean(0))
    order = sorted(members, key=lambda i: -float(E[i] @ c))
    given = Counter(face_names[faces[i]["id"]] for i in members if faces[i]["id"] in face_names)
    known = given.most_common(1)[0][0] if given else None
    years = sorted({faces[i]["year"] for i in members if faces[i]["year"]})
    card = {"faces": [faces[i]["id"] for i in order],
            "files": len({faces[i]["file"] for i in members}),
            "years": [years[0], years[-1]] if years else None,
            "named_before": sum(given.values()), "_c": c}
    if known:
        card["status"], card["name"] = ("skipped" if known == "__skip" else "known"), known
    else:
        nm, s = knn_name(c, KNN_SIM)
        card["status"], card["name"], card["sim"] = ("suggested", nm, round(s, 2)) if nm else ("new", "", round(s, 2))
    out.append(card)

# ── 4. פנים בודדות ──
auto_single = {}
for i in singles:
    fid = faces[i]["id"]
    if fid in face_names or fid in excluded: continue
    nm, _ = knn_name(E[i], SINGLE_SIM)
    if nm: auto_single[fid] = nm

# סדר: חדשים גדולים והצעות קודם, אחר כך ידועים, מדולגים בסוף
rank = {"suggested": 0, "new": 1, "known": 2, "skipped": 3}
out.sort(key=lambda c: (rank[c["status"]], -len(c["faces"])))
C = np.array([c["_c"] for c in out]) if out else np.zeros((0, 512))
S = C @ C.T
for n, c in enumerate(out):
    c["id"] = f"k{n+1}"
for n, c in enumerate(out):
    cand = sorted(((float(S[n, m]), out[m]["id"]) for m in range(len(out))
                   if m != n and S[n, m] >= 0.30 and out[m]["status"] in ("known", "new", "suggested")), reverse=True)
    c["similar"] = [cid for _, cid in cand[:3]]
for c in out: c.pop("_c")

res = {"clusters": out, "auto_single": auto_single, "unclustered": len(singles), "total_faces": len(faces)}
(DATA/"clusters.json").write_text(json.dumps(res, ensure_ascii=False))
names["cards"] = {}          # מזהי כרטיסים התחלפו — ההחלטות שמורות ב-face_names
names["auto_names"] = auto_single
(DATA/"names.json").write_text(json.dumps(names, ensure_ascii=False, indent=1))
st = Counter(c["status"] for c in out)
print(f"פנים: {len(faces)} | כרטיסים: {len(out)} {dict(st)} | בודדות: {len(singles)} (שויכו אוטומטית: {len(auto_single)})")
print("הצעות:", Counter(c["name"] for c in out if c["status"] == "suggested").most_common(15))
print("חדשים גדולים:", [len(c["faces"]) for c in out if c["status"] == "new"][:20])
