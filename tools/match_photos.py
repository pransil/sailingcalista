#!/usr/bin/env python3
"""Match the lost CruiserSat photos to your own originals, post by post.

1. Export your originals for Oct 2020 - Jun 2022 into folders (see the
   README section "Restoring the lost photos"), e.g.
       ~/CalistaOriginals/apple     (from Apple Photos)
       ~/CalistaOriginals/google    (from Google Takeout, unzipped)
2. Run:
       python3 tools/match_photos.py ~/CalistaOriginals/apple ~/CalistaOriginals/google
   Your browser opens a page showing each post's text with an empty box where
   every lost photo was, and beside it your photos taken around that date.
3. Click a box, then click the matching photo. It is resized and saved into
   content/images/ straight away. Close with Ctrl-C in Terminal when done.
4. Publish:  git add . && git commit -m "Restore photos" && git push

You can stop and come back any time; progress is kept.
HEIC files (iPhone format) need:  pip3 install pillow-heif
"""
import argparse
import hashlib
import html
import io
import json
import os
import re
import sys
import threading
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from PIL import Image, ImageOps

from imagetools import save_web_image

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIC = True
except ImportError:
    HEIC = False

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
CACHE = ROOT / ".match_cache"
EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".gif"} | ({".heic", ".heif"} if HEIC else set())
IMG = re.compile(r"!\[([^\]]*)\]\(\{static\}/(images/[^)]+)\)\n?(\*[^*\n]+\*)?")
LOCK = threading.Lock()


# ---------------------------------------------------------------- originals
def exif_date(path):
    try:
        with Image.open(path) as im:
            ex = im.getexif()
            raw = ex.get_ifd(0x8769).get(36867) or ex.get(306)  # DateTimeOriginal / DateTime
        if raw:
            return datetime.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass
    return None


_TITLES = {}  # folder -> {photo title: timestamp}, read from Takeout .json files


def _ts(jpath):
    try:
        meta = json.loads(Path(jpath).read_text(encoding="utf-8"))
        return meta.get("title"), int(meta["photoTakenTime"]["timestamp"])
    except Exception:
        return None, None


def _utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).replace(tzinfo=None)


def takeout_date(path, jsons):
    """Google Takeout keeps each photo's date in a .json file next to it.
    The .json name is the photo name plus ".json" or
    ".supplemental-metadata.json", often cut short; copies are named
    "IMG_1(1).jpg" with "IMG_1.jpg.supplemental-metadata(1).json"; edited
    copies "IMG_1-edited.jpg" share the original's .json."""
    name = path.name
    m = re.match(r"^(.*)\((\d+)\)(\.[^.]+)$", name)
    base, dup = (m.group(1) + m.group(3), f"({m.group(2)})") if m else (name, "")
    base = re.sub(r"-edited(?=\.[^.]+$)", "", base)
    for j in sorted(jsons, key=len):
        if j.startswith(base + ".") and (dup in j if dup else not re.search(r"\(\d+\)\.json$", j)):
            title, ts = _ts(path.parent / j)
            if ts:
                return _utc(ts)
    # Fall back to the "title" stored inside the .json files (handles names
    # Google shortened). Read once per folder.
    folder = str(path.parent)
    if folder not in _TITLES:
        idx = {}
        for j in jsons:
            title, ts = _ts(path.parent / j)
            if title and ts:
                idx.setdefault(title, ts)
        _TITLES[folder] = idx
    idx = _TITLES[folder]
    for t in (name, base):
        if t in idx:
            return _utc(idx[t])
    if len(name) >= 40:  # Google cut both names short
        for t, ts in idx.items():
            if t.startswith(name[:40]) or name.startswith(t[:40]):
                return _utc(ts)
    return None


def photo_date(p, jsons):
    """Best guess of when a photo was taken, and where that came from."""
    g = takeout_date(p, jsons)
    e = exif_date(p)
    if g and e and abs(g - e) <= timedelta(hours=15):
        return e, "camera"        # same moment; the camera's clock is local time
    if g:
        return g, "google"        # Google's date (includes dates you corrected there)
    if e:
        return e, "camera"
    return datetime.fromtimestamp(p.stat().st_mtime), "file"


def scan(folders, report=None):
    """Index every photo in the folders with the date it was taken."""
    CACHE.mkdir(exist_ok=True)
    cache_file = CACHE / "dates2.json"
    try:
        cache = json.loads(cache_file.read_text())
    except Exception:
        cache = {}
    photos, skipped_heic, n = {}, 0, 0
    for folder in folders:
        folder = Path(folder).expanduser().resolve()
        label = folder.name
        for dirpath, _, files in os.walk(folder):
            jsons = {f for f in files if f.endswith(".json")}
            for f in files:
                p = Path(dirpath) / f
                ext = p.suffix.lower()
                if ext in (".heic", ".heif") and not HEIC:
                    skipped_heic += 1
                    if report is not None:
                        report.append(("skipped-heic", p))
                    continue
                if ext not in EXTS:
                    continue
                st = p.stat()
                key = f"{p}|{st.st_size}|{int(st.st_mtime)}"
                if key in cache:
                    when, how = cache[key]
                else:
                    d, how = photo_date(p, jsons)
                    when = d.isoformat(timespec="minutes")
                    if how != "file":  # don't remember guesses; retry them next time
                        cache[key] = [when, how]
                pid = hashlib.sha1(str(p).encode()).hexdigest()[:12]
                photos[pid] = {"id": pid, "path": str(p), "name": f, "source": label,
                               "when": when, "how": how}
                n += 1
                if n % 1000 == 0:
                    print(f"  indexed {n} photos…")
                    cache_file.write_text(json.dumps(cache))
    cache_file.write_text(json.dumps(cache))
    return photos, skipped_heic


def check_day(day, folders, photos, report):
    """Explain what the tool sees for one day: --check 2021-03-02"""
    d = datetime.strptime(day, "%Y-%m-%d")
    lo, hi = (d - timedelta(hours=14)).isoformat(), (d + timedelta(hours=38)).isoformat()
    shown = sorted((p for p in photos.values() if p["when"][:10] == day), key=lambda p: p["when"])
    print(f"\n== Photos the tool places on {day}: {len(shown)}")
    for p in shown:
        print(f"   {p['when'][11:]}  {p['how']:6}  {p['path']}")
    by_path = {p["path"]: p for p in photos.values()}
    print(f"\n== Google .json files saying a photo was taken on/near {day} (UTC):")
    found = 0
    for folder in folders:
        for dirpath, _, files in os.walk(Path(folder).expanduser().resolve()):
            for f in files:
                if not f.endswith(".json"):
                    continue
                title, ts = _ts(Path(dirpath) / f)
                if not ts or not (lo <= _utc(ts).isoformat() < hi):
                    continue
                found += 1
                stem = Path(title or "").stem
                cand = [x for x in files if not x.endswith(".json") and
                        (x == title or x.startswith(stem) or
                         (len(x) >= 40 and stem.startswith(Path(x).stem[:40])))]
                status = []
                for c in cand or ["(no photo file next to it)"]:
                    p = by_path.get(str(Path(dirpath) / c))
                    if p:
                        status.append(f"{c} -> tool date {p['when']} ({p['how']})")
                    elif c.lower().endswith((".heic", ".heif")) and not HEIC:
                        status.append(f"{c} -> SKIPPED: HEIC (pip3 install pillow-heif)")
                    elif Path(c).suffix.lower() in (".mov", ".mp4", ".m4v", ".3gp"):
                        status.append(f"{c} -> video, ignored")
                    else:
                        status.append(f"{c} -> NOT INDEXED")
                print(f"   {_utc(ts).isoformat(timespec='minutes')}  {title}")
                for s_ in status:
                    print(f"        {s_}")
    if not found:
        print("   none. If Google Photos shows photos on this day, they are probably not in")
        print("   this export (check every Takeout zip was unzipped into this folder).")
    heic = sum(1 for k, _ in report if k == "skipped-heic")
    if heic:
        print(f"\nNOTE: {heic} HEIC photos were skipped in total. Fix:  pip3 install pillow-heif")


# ---------------------------------------------------------------- posts
def load_posts():
    """Posts that still have missing photos, as text + slot segments."""
    posts = []
    for f in sorted((CONTENT / "posts").glob("*.md")):
        text = f.read_text(encoding="utf-8")
        head, _, body = text.partition("\n\n")
        meta = dict(re.findall(r"^(\w+):\s*(.*)$", head, re.M))
        segs, last, n, missing = [], 0, 0, 0
        for m in IMG.finditer(body):
            n += 1
            segs.append({"t": "text", "v": plain(body[last:m.start()])})
            rel = m.group(2)
            exists = (CONTENT / rel).exists()
            missing += rel.startswith("images/cruisersat/") and not exists
            segs.append({"t": "img", "n": n, "rel": rel, "exists": exists,
                         "lost": rel.startswith("images/cruisersat/"),
                         "cap": (m.group(3) or "").strip("*")})
            last = m.end()
        segs.append({"t": "text", "v": plain(body[last:])})
        total_lost = sum(1 for s in segs if s.get("lost"))
        if total_lost:
            posts.append({"file": f.name, "title": meta.get("Title", f.stem),
                          "date": meta.get("Date", "")[:10], "missing": missing,
                          "lost": total_lost, "segs": [s for s in segs if s.get("v") != ""]})
    return posts


def plain(md):
    md = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", md)
    md = re.sub(r"<[^>]+>", "", md)
    md = re.sub(r"[*_#>]+", "", md)
    return re.sub(r"\n{2,}", "\n\n", md).strip()


# ---------------------------------------------------------------- server
def thumb(photo, size):
    out = CACHE / f"t{size}" / f"{photo['id']}.jpg"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(photo["path"]) as im:
            im = ImageOps.exif_transpose(im)
            im.thumbnail((size, size))
            im.convert("RGB").save(out, "JPEG", quality=80)
    return out.read_bytes()


def make_handler(photos, assign_file):
    try:
        assigned = json.loads(assign_file.read_text())
    except Exception:
        assigned = {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, body, ctype="application/json", code=200):
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
            elif isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store" if "json" in ctype else "max-age=3600")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == "/":
                    return self.send(PAGE, "text/html; charset=utf-8")
                if u.path == "/api/posts":
                    return self.send({"posts": load_posts(), "assigned": assigned})
                if u.path == "/api/candidates":
                    d = datetime.strptime(q["date"], "%Y-%m-%d")
                    lo = d - timedelta(days=int(q.get("before", 7)))
                    hi = d + timedelta(days=int(q.get("after", 2)) + 1)
                    used = {v for v in assigned.values() if v}
                    out = [dict(p, used=p["id"] in used) for p in photos.values()
                           if lo.isoformat() <= p["when"] < hi.isoformat()]
                    out.sort(key=lambda p: p["when"])
                    return self.send(out)
                if u.path.startswith("/thumb/") or u.path.startswith("/big/"):
                    pid = u.path.rsplit("/", 1)[-1]
                    size = 320 if u.path.startswith("/thumb/") else 1400
                    return self.send(thumb(photos[pid], size), "image/jpeg")
                if u.path.startswith("/content/"):
                    rel = unquote(u.path[len("/content/"):])
                    p = (CONTENT / rel).resolve()
                    if CONTENT.resolve() in p.parents and p.is_file():
                        return self.send(p.read_bytes(), "image/jpeg")
                return self.send({"error": "not found"}, code=404)
            except Exception as e:
                return self.send({"error": str(e)}, code=500)

        def do_POST(self):
            u = urlparse(self.path)
            raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if u.path == "/api/upload":  # a photo picked from the computer
                rel = parse_qs(u.query).get("rel", [""])[0]
                body = {}
            else:
                body = json.loads(raw or b"{}")
                rel = body.get("rel", "")
            if not rel.startswith("images/cruisersat/") or ".." in rel:
                return self.send({"error": "bad slot"}, code=400)
            dest = CONTENT / rel
            try:
                with LOCK:
                    if u.path == "/api/assign":
                        photo = photos[body["photo"]]
                        save_web_image(photo["path"], dest)
                        assigned[rel] = photo["id"]
                    elif u.path == "/api/upload":
                        if len(raw) < 100:
                            return self.send({"error": "empty file"}, code=400)
                        save_web_image(raw, dest)  # raises if it isn't an image
                        assigned[rel] = "file:" + unquote(self.headers.get("X-Filename", ""))
                    elif u.path == "/api/clear":
                        dest.unlink(missing_ok=True)
                        assigned.pop(rel, None)
                    else:
                        return self.send({"error": "not found"}, code=404)
                    assign_file.write_text(json.dumps(assigned, indent=1))
                return self.send({"ok": True, "assigned": assigned})
            except Exception as e:
                msg = str(e)
                if "cannot identify image" in msg:
                    msg = "That file isn't a photo this tool can read" + \
                          ("" if HEIC else " (for HEIC: pip3 install pillow-heif)")
                return self.send({"error": msg}, code=500)

    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+", help="folders of exported original photos")
    ap.add_argument("--port", type=int, default=8017)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--check", metavar="YYYY-MM-DD", help="explain which photos the tool sees on one day, then exit")
    a = ap.parse_args()
    for f in a.folders:
        if not Path(f).expanduser().is_dir():
            sys.exit(f"Folder not found: {f}")

    print("Reading photo dates (first run takes a few minutes for thousands of photos)…")
    report = []
    photos, skipped_heic = scan(a.folders, report)
    by_how = {}
    for p in photos.values():
        by_how[p["how"]] = by_how.get(p["how"], 0) + 1
    print(f"Found {len(photos)} photos  (dates from: " +
          ", ".join(f"{k} {v}" for k, v in sorted(by_how.items())) + ")")
    if skipped_heic:
        print(f"NOTE: skipped {skipped_heic} HEIC photos. To include them:  pip3 install pillow-heif")
    if by_how.get("file"):
        print(f"NOTE: {by_how['file']} photos had no date inside them; using the file date, "
              "which may be the export date rather than when they were taken.")

    if a.check:
        check_day(a.check, a.folders, photos, report)
        return

    posts = load_posts()
    left = sum(p["missing"] for p in posts)
    print(f"{left} lost photos still to match in {sum(1 for p in posts if p['missing'])} posts.")

    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(photos, CACHE / "assignments.json"))
    url = f"http://127.0.0.1:{a.port}/"
    print(f"\nOpen {url}  (Ctrl-C here when you're done)")
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    left = sum(p["missing"] for p in load_posts())
    print(f"\nStopped. {left} lost photos still unmatched.")
    print('To publish what you matched:  git add . && git commit -m "Restore photos" && git push')


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Match lost photos – Sailing Calista</title>
<style>
:root{--ink:#1d2733;--soft:#5b6670;--sea:#1b6a8a;--coral:#c8553d;--sand:#f7f3ec;--paper:#fff;--rule:#e2dccf;--ok:#2f7d4f}
*{box-sizing:border-box}html,body{margin:0;height:100%}
body{font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);background:var(--sand);display:grid;grid-template-rows:auto 1fr;}
header{display:flex;gap:.75rem;align-items:center;flex-wrap:wrap;padding:.6rem 1rem;background:var(--paper);border-bottom:1px solid var(--rule)}
header h1{font-size:1rem;margin:0 .5rem 0 0}
select,button,input{font:inherit}
select{max-width:28rem;padding:.3rem}
button{padding:.3rem .7rem;border:1px solid var(--rule);background:var(--paper);border-radius:6px;cursor:pointer}
button:hover{border-color:var(--sea)}
.progress{margin-left:auto;color:var(--soft)}
.progress b{color:var(--ink)}
main{display:grid;grid-template-columns:minmax(22rem,1fr) minmax(24rem,1.25fr);min-height:0}
#post{overflow:auto;padding:1rem 1.25rem 4rem;border-right:1px solid var(--rule)}
#post h2{margin:.2rem 0 0;font-size:1.35rem}
#post .date{color:var(--soft);margin-bottom:1rem}
#post p{margin:0 0 .8rem;white-space:pre-wrap}
.slot{display:grid;grid-template-columns:7.5rem 1fr;gap:.75rem;align-items:center;margin:.4rem 0 1rem;padding:.5rem;border:2px dashed #c9bfae;border-radius:8px;background:#fbf8f2;cursor:pointer}
.slot.sel{border-color:var(--coral);border-style:solid;background:#fff5f2}
.slot.done{border-style:solid;border-color:var(--ok);background:#f2faf5}
.slot.kept{cursor:default;opacity:.75;border-style:solid;border-color:var(--rule);background:var(--paper)}
.slot .box{width:7.5rem;height:5.6rem;border-radius:4px;background:#ebe5da center/cover no-repeat;display:grid;place-items:center;color:var(--soft);font-size:.8rem;text-align:center}
.slot .cap{font-style:italic}
.slot .meta{font-size:.8rem;color:var(--soft)}
.slot .clear,.slot .pick{font-size:.75rem;padding:.1rem .4rem;margin-top:.3rem}
.slot.drag{border-color:var(--sea);border-style:solid;background:#eef6fa}
#cands{overflow:auto;padding:.75rem 1rem 4rem}
.ctl{display:flex;gap:.6rem;align-items:center;flex-wrap:wrap;margin-bottom:.5rem;color:var(--soft)}
.ctl input[type=number]{width:3.5rem;padding:.15rem .3rem}
.hint{background:#fff;border:1px solid var(--rule);border-radius:6px;padding:.5rem .75rem;margin-bottom:.75rem}
.day{margin:1rem 0 .35rem;font-weight:600}
.day.post{color:var(--coral)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:6px}
.ph{position:relative;aspect-ratio:4/3;border-radius:4px;overflow:hidden;background:#ddd;cursor:pointer;border:3px solid transparent}
.ph img{width:100%;height:100%;object-fit:cover;display:block}
.ph:hover{border-color:var(--sea)}
.ph .tag{position:absolute;left:4px;bottom:4px;background:rgba(0,0,0,.6);color:#fff;font-size:.7rem;padding:0 .3rem;border-radius:3px}
.ph .zoom{position:absolute;right:4px;top:4px;background:rgba(0,0,0,.55);color:#fff;border:0;border-radius:3px;font-size:.75rem;padding:.05rem .35rem}
.ph.used::after{content:"✓ used";position:absolute;right:4px;bottom:4px;background:var(--ok);color:#fff;font-size:.7rem;padding:0 .3rem;border-radius:3px}
#zoom{position:fixed;inset:0;background:rgba(0,0,0,.85);display:none;place-items:center;z-index:9;cursor:zoom-out}
#zoom img{max-width:94vw;max-height:90vh}
#zoom div{color:#fff;text-align:center;margin-top:.4rem}
#toast{position:fixed;bottom:1rem;left:50%;transform:translateX(-50%);background:var(--ink);color:#fff;padding:.5rem 1rem;border-radius:6px;display:none}
@media (max-width:900px){main{grid-template-columns:1fr}#post{border-right:0;border-bottom:1px solid var(--rule);max-height:50vh}}
</style></head><body>
<header>
  <h1>Match lost photos</h1>
  <button id="prev" title="Previous post">◀</button>
  <select id="pick"></select>
  <button id="next" title="Next post">▶</button>
  <label><input type="checkbox" id="onlyleft" checked> only posts with photos left</label>
  <span class="progress" id="prog"></span>
</header>
<main>
  <section id="post"></section>
  <section id="cands">
    <div class="hint" id="hint">Click an empty box on the left, then click the photo that belongs there.</div>
    <div class="ctl">Show photos from
      <input type="number" id="before" min="0" max="60" value="7"> days before to
      <input type="number" id="after" min="0" max="30" value="2"> days after the post date ·
      <select id="src"><option value="">all sources</option></select>
    </div>
    <div id="clist"></div>
  </section>
</main>
<div id="zoom"><div><img id="zimg" alt=""><div id="zcap"></div></div></div>
<div id="toast"></div>
<input type="file" id="file" accept="image/*,.heic,.heif" hidden>
<script>
let posts=[], assigned={}, cur=0, sel=null, cands=[];
const $=id=>document.getElementById(id);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function toast(m){const t=$('toast');t.textContent=m;t.style.display='block';clearTimeout(t._h);t._h=setTimeout(()=>t.style.display='none',1800)}
async function load(){
  const r=await (await fetch('/api/posts')).json(); posts=r.posts; assigned=r.assigned;
  fillPicker(); render();
}
function visible(){return posts.map((p,i)=>i).filter(i=>!$('onlyleft').checked||posts[i].missing>0||i===cur)}
function fillPicker(){
  const s=$('pick'); s.innerHTML='';
  for(const i of visible()){const p=posts[i];const o=document.createElement('option');o.value=i;
    o.textContent=`${p.date}  ${p.title}  (${p.missing ? p.missing+' left' : 'done'})`;s.appendChild(o)}
  s.value=cur;
  const left=posts.reduce((a,p)=>a+p.missing,0), all=posts.reduce((a,p)=>a+p.lost,0);
  $('prog').innerHTML=`<b>${all-left}</b> of ${all} lost photos matched`;
}
function render(){
  const p=posts[cur]; if(!p){$('post').innerHTML='<p>Nothing left to match.</p>';return}
  let h=`<h2>${esc(p.title)}</h2><div class="date">${p.date} · ${p.lost-p.missing} of ${p.lost} matched</div>`;
  for(const s of p.segs){
    if(s.t==='text'){ if(s.v) h+=s.v.split(/\n\n/).map(x=>`<p>${esc(x)}</p>`).join(''); continue }
    if(!s.lost){h+=`<div class="slot kept"><div class="box" style="background-image:url('/content/${encodeURI(s.rel)}')"></div><div class="meta">Photo #${s.n} (not lost)${s.cap?` · <span class="cap">${esc(s.cap)}</span>`:''}</div></div>`;continue}
    const done=s.exists, isSel=sel===s.rel;
    const bg=done?`style="background-image:url('/content/${encodeURI(s.rel)}?v=${Date.now()}')"`:'';
    h+=`<div class="slot ${done?'done':''} ${isSel?'sel':''}" data-rel="${esc(s.rel)}">
      <div class="box" ${bg}>${done?'':'#'+s.n+'<br>empty'}</div>
      <div>${s.cap?`<div class="cap">“${esc(s.cap)}”</div>`:'<div class="meta">(no caption)</div>'}
      <div class="meta">Photo #${s.n} of this post${done?' · matched':''}</div>
      ${done?'<button class="clear">Remove</button> ':''}<button class="pick" title="Or drag a photo file onto this box">📁 ${done?'Replace with':'Use'} a photo from my computer…</button></div></div>`;
  }
  $('post').innerHTML=h;
  $('post').querySelectorAll('.slot[data-rel]').forEach(el=>{
    el.onclick=e=>{ if(e.target.classList.contains('clear')){clearSlot(el.dataset.rel);return}
      if(e.target.classList.contains('pick')){ uploadRel=el.dataset.rel; $('file').value=''; $('file').click(); return }
      sel=el.dataset.rel; render(); };
    el.ondragover=e=>{e.preventDefault(); el.classList.add('drag')};
    el.ondragleave=()=>el.classList.remove('drag');
    el.ondrop=e=>{e.preventDefault(); el.classList.remove('drag');
      const f=e.dataTransfer.files&&e.dataTransfer.files[0]; if(f) upload(f, el.dataset.rel)};
  });
  $('hint').textContent= sel ? 'Now click the photo that belongs in the highlighted box (🔍 enlarges). Not here? Use 📁 in the box, or drag a photo file onto it.' :
    'Click an empty box on the left, then click the photo that belongs there. Not here? Use 📁 in the box, or drag a photo file onto it.';
  loadCands();
}
async function loadCands(){
  const p=posts[cur]; if(!p) return;
  const key=[p.date,$('before').value,$('after').value].join('|');
  if(loadCands._k!==key){ loadCands._k=key;
    cands=await (await fetch(`/api/candidates?date=${p.date}&before=${$('before').value}&after=${$('after').value}`)).json();
    const srcs=[...new Set(cands.map(c=>c.source))], s=$('src'), v=s.value;
    s.innerHTML='<option value="">all sources</option>'+srcs.map(x=>`<option>${esc(x)}</option>`).join(''); s.value=srcs.includes(v)?v:'';
  }
  const used=new Set(Object.values(assigned)), src=$('src').value;
  let h='', day='';
  const list=cands.filter(c=>!src||c.source===src);
  if(!list.length) h='<p>No photos in this date range. Widen the range above, or check the folders you gave.</p>';
  for(const c of list){
    const d=c.when.slice(0,10);
    if(d!==day){ if(day) h+='</div>'; day=d;
      h+=`<div class="day ${d===p.date?'post':''}">${new Date(d+'T12:00').toDateString()}${d===p.date?' — post date':''}</div><div class="grid">`; }
    h+=`<div class="ph ${used.has(c.id)?'used':''}" data-id="${c.id}" title="${esc(c.name)} · ${c.when.replace('T',' ')} · ${esc(c.source)}">
      <img loading="lazy" src="/thumb/${c.id}" alt=""><span class="tag">${c.when.slice(11)} ${esc(c.source)}</span>
      <button class="zoom" data-id="${c.id}">🔍</button></div>`;
  }
  if(day) h+='</div>';
  $('clist').innerHTML=h;
  $('clist').querySelectorAll('.ph').forEach(el=>el.onclick=e=>{
    const id=el.dataset.id;
    if(e.target.classList.contains('zoom')){ const c=cands.find(x=>x.id===id);
      $('zimg').src='/big/'+id; $('zcap').textContent=`${c.name} · ${c.when.replace('T',' ')} · ${c.source}`; $('zoom').style.display='grid'; return }
    assign(id);
  });
}
async function assign(id){
  if(!sel){toast('First click an empty box on the left');return}
  const rel=sel; toast('Saving…');
  const r=await (await fetch('/api/assign',{method:'POST',body:JSON.stringify({rel,photo:id})})).json();
  if(r.error){toast('Error: '+r.error);return}
  saved(rel, r);
}
function saved(rel, r){
  assigned=r.assigned; toast('Saved ✓');
  const p=posts[cur];
  for(const s of p.segs) if(s.rel===rel){ if(!s.exists) p.missing--; s.exists=true }
  const next=p.segs.find(s=>s.lost&&!s.exists); sel=next?next.rel:null;
  fillPicker(); render();
}
let uploadRel=null;
async function upload(file, rel){
  toast('Saving '+file.name+'…');
  const r=await (await fetch('/api/upload?rel='+encodeURIComponent(rel),{method:'POST',
     headers:{'X-Filename':encodeURIComponent(file.name)}, body:file})).json();
  if(r.error){toast('Error: '+r.error);return}
  saved(rel, r);
}
async function clearSlot(rel){
  const r=await (await fetch('/api/clear',{method:'POST',body:JSON.stringify({rel})})).json();
  if(r.error){toast('Error: '+r.error);return}
  assigned=r.assigned; const p=posts[cur];
  for(const s of p.segs) if(s.rel===rel&&s.exists){ s.exists=false; p.missing++ }
  sel=rel; fillPicker(); render();
}
function go(i){ cur=i; const p=posts[cur]; const f=p&&p.segs.find(s=>s.lost&&!s.exists); sel=f?f.rel:null;
  fillPicker(); render(); $('post').scrollTop=0; $('cands').scrollTop=0 }
$('pick').onchange=e=>go(+e.target.value);
$('prev').onclick=()=>{const v=visible(),k=v.indexOf(cur); if(k>0) go(v[k-1])};
$('next').onclick=()=>{const v=visible(),k=v.indexOf(cur); if(k<v.length-1) go(v[k+1])};
$('onlyleft').onchange=fillPicker;
$('before').onchange=$('after').onchange=loadCands; $('src').onchange=loadCands;
$('file').onchange=e=>{ const f=e.target.files[0]; if(f&&uploadRel) upload(f, uploadRel) };
$('zoom').onclick=()=>$('zoom').style.display='none';
load().then(()=>{ const i=posts.findIndex(p=>p.missing>0); go(i<0?0:i) });
</script></body></html>"""

if __name__ == "__main__":
    main()
