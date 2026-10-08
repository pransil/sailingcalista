#!/usr/bin/env python3
"""Start a new blog post, with photos resized and placed for you.

    python tools/new_post.py "Lake Brunner" ~/Pictures/nz/*.jpg --category NZ

Creates content/posts/YYYY-MM-DD-lake-brunner.md with one image line (and a
caption line to fill in) per photo, and copies the photos, shrunk to web
size, into content/images/YYYY/MM/.  Open the .md file, write the story
around the photos, then commit and push.

Options:
    --date YYYY-MM-DD   post date (default: today)
    --category NAME     e.g. NZ, Fiji, Tonga (default: Uncategorized)
    --draft             mark the post as a draft (not published until you
                        delete the "Status: draft" line)
"""
import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

from imagetools import save_web_image

ROOT = Path(__file__).resolve().parent.parent


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("title")
    ap.add_argument("photos", nargs="*")
    ap.add_argument("--date")
    ap.add_argument("--category", default="Uncategorized")
    ap.add_argument("--draft", action="store_true")
    a = ap.parse_args()

    when = datetime.strptime(a.date, "%Y-%m-%d") if a.date else datetime.now()
    slug = slugify(a.title)
    post = ROOT / "content" / "posts" / f"{when:%Y-%m-%d}-{slug}.md"
    if post.exists():
        sys.exit(f"{post.relative_to(ROOT)} already exists")
    existing = {m.group(1) for f in (ROOT / "content" / "posts").glob("*.md")
                for m in [re.search(r"^Slug:\s*(\S+)", f.read_text(encoding="utf-8"), re.M)] if m}
    if slug in existing:
        sys.exit(f'A post with the address /{slug}/ already exists; pick a different title.')

    img_dir = ROOT / "content" / "images" / f"{when:%Y}" / f"{when:%m}"
    lines = []
    for p in a.photos:
        p = Path(p).expanduser()
        if not p.is_file():
            sys.exit(f"photo not found: {p}")
        ext = ".png" if p.suffix.lower() == ".png" else ".jpg"
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", p.stem) + ext
        dest = img_dir / name
        n = 2
        while dest.exists():
            dest = img_dir / f"{Path(name).stem}-{n}{ext}"
            n += 1
        save_web_image(str(p), dest)
        rel = dest.relative_to(ROOT / "content").as_posix()
        lines.append(f"![]({{static}}/{rel})\n*Caption for {p.name} (or delete this line)*\n")
        print(f"  photo -> content/{rel}")

    meta = [f"Title: {a.title}", f"Date: {when:%Y-%m-%d %H:%M}", f"Category: {a.category}",
            f"Slug: {slug}", "Author: Pat"]
    if a.draft:
        meta.append("Status: draft")
    body = "Write the first paragraph here. It also becomes the preview on the home page.\n\n"
    body += "\n".join(lines)
    post.write_text("\n".join(meta) + "\n\n" + body, encoding="utf-8")
    print(f"Created {post.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
