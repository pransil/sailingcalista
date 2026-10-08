#!/usr/bin/env python3
"""Put one of your original photos in place of a missing one, resized for the web.

    python tools/place_photo.py cruisersat/101157756.jpg ~/Pictures/IMG_2041.JPG

The first argument is the NAME from missing_photos.html (the path under
content/images/). Add --force to replace a photo that is already there.
"""
import argparse
import sys
from pathlib import Path

from imagetools import save_web_image

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name")
    ap.add_argument("photo")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    name = a.name.removeprefix("content/").removeprefix("images/")
    dest = ROOT / "content" / "images" / name
    used = any(f"{{static}}/images/{name})" in p.read_text(encoding="utf-8")
               for p in (ROOT / "content").glob("*/*.md"))
    if not used:
        sys.exit(f"No post uses images/{name}; check the name in missing_photos.html")
    if dest.exists() and not a.force:
        sys.exit(f"{dest.relative_to(ROOT)} already exists (use --force to replace it)")
    src = Path(a.photo).expanduser()
    if not src.is_file():
        sys.exit(f"photo not found: {src}")
    w, h = save_web_image(str(src), dest)
    print(f"Saved {dest.relative_to(ROOT)} ({w}x{h})")


if __name__ == "__main__":
    main()
