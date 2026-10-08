#!/usr/bin/env python3
"""Download (or copy) every photo the blog uses into content/images/,
shrunk to web size (1600 px on the long side).

Run this on your own computer, BEFORE you cancel the WordPress hosting:

    python tools/fetch_images.py

Options:
    --uploads-dir PATH   a local copy of WordPress's wp-content/uploads folder
                         (from GoDaddy's file manager / a backup). Photos found
                         there are used instead of downloading them.
    --workers N          parallel downloads (default 6)
    --manifest PATH      image list (default: image_manifest.csv)

It is safe to run repeatedly: photos already in content/images are skipped.
Anything that fails is listed in fetch_failures.csv so you can retry or
replace it by hand (just drop a photo with the right name into place).

Note: about 490 photos in the 2020-2023 posts are not on your WordPress
site at all; they live on CruiserSat's Amazon S3 storage. This script
downloads those too, but only while CruiserSat keeps them online.
"""
import argparse
import csv
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote

from imagetools import save_web_image

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
UA = "Mozilla/5.0 (SailingCalista image migration)"


def fetch(url, tries=3):
    url = quote(url, safe=":/%?=&~+@")
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
                if len(data) < 100:
                    raise ValueError("response too small to be an image")
                return data
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                raise  # not there; don't retry this URL
            last = e
        except Exception as e:  # network hiccup: wait and retry
            last = e
        time.sleep(1.5 * (i + 1))
    raise last


def local_candidates(uploads_dir, rel):
    if not uploads_dir or not rel:
        return []
    p = Path(uploads_dir) / rel
    stem, suf = p.stem, p.suffix
    names = [p.name]
    names.append(stem[:-7] + suf if stem.endswith("-scaled") else stem + "-scaled" + suf)
    return [p.with_name(n) for n in names]


def process(row, uploads_dir):
    dest = CONTENT / row["local_path"]
    if dest.exists():
        return "skipped", row["local_path"], ""
    for cand in local_candidates(uploads_dir, row["uploads_relative_path"]):
        if cand.is_file():
            try:
                save_web_image(str(cand), dest)
                return "copied", row["local_path"], str(cand)
            except Exception as e:  # unreadable file: fall back to download
                pass
    errors = []
    for url in row["urls"].split():
        try:
            save_web_image(fetch(url), dest)
            return "downloaded", row["local_path"], url
        except Exception as e:
            errors.append(f"{url} -> {e}")
    return "failed", row["local_path"], " | ".join(errors)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--uploads-dir")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--manifest", default=str(ROOT / "image_manifest.csv"))
    args = ap.parse_args()
    if args.uploads_dir and not Path(args.uploads_dir).is_dir():
        sys.exit(f"--uploads-dir not found: {args.uploads_dir}")

    with open(args.manifest, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    print(f"{len(rows)} photos in the manifest")

    counts, failures = {}, []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(process, r, args.uploads_dir) for r in rows]
        for i, fut in enumerate(as_completed(futs), 1):
            status, path, info = fut.result()
            counts[status] = counts.get(status, 0) + 1
            if status == "failed":
                failures.append((path, info))
                print(f"  FAILED {path}")
            if i % 50 == 0 or i == len(rows):
                print(f"  {i}/{len(rows)} " + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))

    fail_file = ROOT / "fetch_failures.csv"
    if failures:
        with open(fail_file, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["local_path", "errors"])
            w.writerows(sorted(failures))
        print(f"\n{len(failures)} photos could not be fetched; see {fail_file.name}")
    else:
        fail_file.unlink(missing_ok=True)
        print("\nAll photos are in place.")
    total = sum(p.stat().st_size for p in (CONTENT / "images").rglob("*") if p.is_file())
    print(f"content/images is now {total / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
