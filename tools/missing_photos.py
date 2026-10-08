#!/usr/bin/env python3
"""Make a checklist (missing_photos.html) of every photo the posts use that
isn't in content/images/ yet, grouped by post, with the post date, the photo's
caption and the sentence just before it, so you can find the matching
original in your own photo library.

    python tools/missing_photos.py          # writes missing_photos.html
    open missing_photos.html                # (Mac) view it in your browser

To fill one in, use place_photo.py with the name shown in the checklist:

    python tools/place_photo.py cruisersat/101157756.jpg ~/Pictures/IMG_2041.JPG

Re-run missing_photos.py any time to see what's left.
"""
import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
IMG = re.compile(r"!\[([^\]]*)\]\(\{static\}/(images/[^)]+)\)\n?(\*[^*\n]+\*)?")


def plain(md):
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)
    md = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", md)
    md = re.sub(r"<[^>]+>", "", md)
    return re.sub(r"\s+", " ", md).strip()


def main():
    groups, total = [], 0
    for f in sorted((CONTENT / "posts").glob("*.md")) + sorted((CONTENT / "pages").glob("*.md")):
        text = f.read_text(encoding="utf-8")
        head, _, body = text.partition("\n\n")
        meta = dict(re.findall(r"^(\w+):\s*(.*)$", head, re.M))
        items, last_end, n = [], 0, 0
        for m in IMG.finditer(body):
            n += 1
            rel = m.group(2)
            if not (CONTENT / rel).exists():
                before = plain(body[last_end:m.start()])[-220:]
                cap = (m.group(3) or "").strip("*")
                items.append((n, rel, cap, before))
            last_end = m.end()
        if items:
            total += len(items)
            groups.append((meta, f, n, items))

    out = ROOT / "missing_photos.html"
    parts = [f"""<!doctype html><meta charset="utf-8"><title>Missing photos</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#222}}
h1{{margin-bottom:.2rem}} h2{{margin:2rem 0 .3rem;font-size:1.15rem}} .d{{color:#666;font-size:.9rem}}
table{{border-collapse:collapse;width:100%}} td{{border-top:1px solid #ddd;padding:.45rem .5rem;vertical-align:top}}
code{{background:#f2f2f2;padding:.1rem .3rem;border-radius:3px;user-select:all;white-space:nowrap}}
.c{{font-style:italic}} .b{{color:#555;font-size:.9rem}}</style>
<h1>Missing photos: {total}</h1>
<p>Find each photo in your library (the post date is the best clue), then run<br>
<code>python tools/place_photo.py NAME path/to/your/photo.jpg</code><br>
using the NAME shown. Re-run <code>python tools/missing_photos.py</code> to refresh this list.</p>"""]
    for meta, f, n, items in groups:
        parts.append(f"<h2>{html.escape(meta.get('Title', f.stem))}</h2>"
                     f"<div class=d>{html.escape(meta.get('Date', '')[:10])} · {len(items)} of {n} photos missing · "
                     f"content/{f.parent.name}/{f.name}</div><table>")
        for i, rel, cap, before in items:
            name = rel[len("images/"):]
            parts.append(f"<tr><td>#{i}</td><td><code>{html.escape(name)}</code></td><td>"
                         + (f"<div class=c>Caption: {html.escape(cap)}</div>" if cap else "")
                         + (f"<div class=b>…{html.escape(before)}</div>" if before else "")
                         + "</td></tr>")
        parts.append("</table>")
    out.write_text("\n".join(parts), encoding="utf-8")
    print(f"{total} missing photos in {len(groups)} posts -> {out.name}")


if __name__ == "__main__":
    main()
