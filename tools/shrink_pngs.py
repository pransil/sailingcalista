#!/usr/bin/env python3
"""Convert large PNG images (screenshots, maps, photos saved as PNG) to JPEG,
which is usually 5-10x smaller, and update the posts to point at the new files.

    python tools/shrink_pngs.py --dry-run     # show what would change
    python tools/shrink_pngs.py               # do it

Only PNGs bigger than --min-kb (default 300 KB) are converted. PNGs that use
transparency are left alone. The PNG is deleted after its JPEG is saved and
every post/page that used it has been updated. image_manifest.csv is updated
too, so fetch_images.py won't download the PNG again.
"""
import argparse
import csv
import io
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
QUALITY = 88  # a little higher than photos, so text in screenshots stays crisp


def uses_transparency(im):
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        alpha = im.convert("RGBA").getchannel("A")
        return alpha.getextrema()[0] < 250
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--min-kb", type=int, default=300)
    a = ap.parse_args()

    docs = {p: p.read_text(encoding="utf-8") for p in CONTENT.glob("*/*.md")}
    renames, before, after, skipped = {}, 0, 0, 0
    for png in sorted((CONTENT / "images").rglob("*.png")):
        size = png.stat().st_size
        if size < a.min_kb * 1024:
            continue
        with Image.open(png) as im:
            im.load()
            if uses_transparency(im):
                skipped += 1
                print(f"  keep (transparent)  {png.relative_to(CONTENT)}")
                continue
            rgb = im.convert("RGB")
        jpg = png.with_suffix(".jpg")
        if jpg.exists():
            jpg = png.with_name(png.stem + "-png.jpg")
        buf = io.BytesIO()
        rgb.save(buf, "JPEG", quality=QUALITY, optimize=True, progressive=True)
        new = len(buf.getvalue())
        if new >= size * 0.8:  # not worth it
            continue
        before += size
        after += new
        old_rel, new_rel = png.relative_to(CONTENT).as_posix(), jpg.relative_to(CONTENT).as_posix()
        renames[old_rel] = new_rel
        print(f"  {size / 1e6:5.1f} MB -> {new / 1e6:4.1f} MB  {old_rel}")
        if not a.dry_run:
            jpg.write_bytes(buf.getvalue())

    if not a.dry_run and renames:
        for p, text in docs.items():
            new_text = text
            for old, new in renames.items():
                new_text = new_text.replace("{static}/" + old + ")", "{static}/" + new + ")")
            if new_text != text:
                p.write_text(new_text, encoding="utf-8")
        man = ROOT / "image_manifest.csv"
        with open(man, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for r in rows:
            r["local_path"] = renames.get(r["local_path"], r["local_path"])
        with open(man, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=rows[0].keys())
            w.writeheader()
            w.writerows(rows)
        for old in renames:  # remove PNGs only after the posts point at the JPEGs
            (CONTENT / old).unlink()

    verb = "Would convert" if a.dry_run else "Converted"
    print(f"\n{verb} {len(renames)} PNGs: {before / 1e6:.0f} MB -> {after / 1e6:.0f} MB "
          f"(saves {(before - after) / 1e6:.0f} MB). Kept {skipped} with transparency.")


if __name__ == "__main__":
    main()
