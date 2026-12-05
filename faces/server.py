#!/usr/bin/env python3
"""
server.py — שרת מקומי לדף מתן השמות. רץ רק על המחשב (127.0.0.1).
    faces/.venv/bin/python faces/server.py   →   http://127.0.0.1:8765/
שומר ל-faces/data/names.json:
  face_names — שם לכל פנים (מקור האמת, שורד קיבוץ מחדש)
  cards      — ההחלטות בדף הנוכחי (לפי מזהה כרטיס)
  excluded   — פנים שסומנו "לא שייך"
"""
import json
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT/"data"
NAMES = DATA/"names.json"

def load_names():
    n = json.loads(NAMES.read_text()) if NAMES.exists() else {}
    for k, v in (("face_names", {}), ("cards", {}), ("excluded", []), ("auto_names", {})):
        n.setdefault(k, v)
    return n

class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT), **k)

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self.path = "/name.html"
        if self.path == "/api/state":
            return self._json({"clusters": json.loads((DATA/"clusters.json").read_text()),
                               "names": load_names()})
        if self.path.startswith(("/data/", "/cache/", "/.venv/")):
            return self.send_error(404)
        return super().do_GET()

    def do_POST(self):
        if self.path != "/api/save":
            return self.send_error(404)
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        cl = json.loads((DATA/"clusters.json").read_text())["clusters"]
        n = load_names()
        cards = body.get("cards", {})
        excluded = set(body.get("excluded", []))
        fn = n["face_names"]
        for c in cl:
            if c["id"] in cards:
                nm = cards[c["id"]]
            elif c["status"] in ("known", "skipped"):
                nm = c["name"]           # זוהה אוטומטית — חל על כל הפנים בכרטיס
            else:
                continue                 # לא טופל — לא משנים
            for f in c["faces"]:
                if f in excluded or not nm:
                    fn.pop(f, None)
                else:
                    fn[f] = nm
        n.update(face_names=fn, cards=cards, excluded=sorted(excluded))
        NAMES.write_text(json.dumps(n, ensure_ascii=False, indent=1))
        people = sorted({v for v in fn.values() if v != "__skip"})
        return self._json({"ok": True, "people": people,
                           "named_faces": sum(1 for v in fn.values() if v != "__skip")})

if __name__ == "__main__":
    print("http://127.0.0.1:8765/", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8765), H).serve_forever()
