#!/usr/bin/env python3
"""Recover lost CruiserSat photos from the Internet Archive's Wayback Machine.

The ~490 photos in the 2020-2023 posts were stored by CruiserSat, which has
shut down. The Wayback Machine saved copies of some CruiserSat photos. This
script asks it ONCE for the full list of your saved photos (fast), then
downloads only the ones it actually has.

    python tools/fetch_from_wayback.py              # look up + download
    python tools/fetch_from_wayback.py --check      # just report how many it has

Safe to stop and re-run: photos already in content/images are skipped.
Afterwards, python tools/missing_photos.py lists whatever is still missing.
"""
import argparse
import csv
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote, unquote, urlencode

from imagetools import save_web_image

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
UA = "Mozilla/5.0 (SailingCalista photo recovery)"
ARCHIVE = "https://web.archive.org"
PREFIX = "s3-us-west-2.amazonaws.com/cruisersat.net/img/uploads/"


def get(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def key_of(url):
    """The part of a CruiserSat address that identifies the photo:
    '<account-id>-<number>' (with or without the encoded slashes)."""
    return unquote(url).rsplit("/", 1)[-1].rstrip(".")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="only report how many are archived")
    ap.add_argument("--pause", type=float, default=1.0, help="seconds between downloads")
    ap.add_argument("--manifest", default=str(ROOT / "image_manifest.csv"))
    ap.add_argument("--archive", default=ARCHIVE, help=argparse.SUPPRESS)  # for testing
    args = ap.parse_args()

    with open(args.manifest, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if "cruisersat.net" in r["urls"]]
    missing = {}
    for r in rows:
        if not (CONTENT / r["local_path"]).exists():
            missing[key_of(r["urls"].split()[0])] = r["local_path"]
    if not missing:
        print("No CruiserSat photos are missing.")
        return

    # All your photos share one account id; ask for everything under it at once.
    account = next(iter(missing)).rsplit("-", 1)[0]
    q = urlencode({"url": PREFIX + account, "matchType": "prefix", "output": "json",
                   "filter": "statuscode:200", "fl": "timestamp,original,mimetype"})
    print(f"{len(missing)} CruiserSat photos missing. Asking the Wayback Machine what it saved…")
    data = json.loads(get(f"{args.archive}/cdx/search/cdx?{q}") or b"[]")
    archived = {}
    for ts, original, mime in data[1:]:  # first row is the header
        k = key_of(original)
        if k in missing and k not in archived:
            archived[k] = (ts, original)
    print(f"The Wayback Machine has {len(archived)} of your {len(missing)} missing photos.")
    if args.check or not archived:
        return

    got, failed = 0, 0
    for i, (k, (ts, original)) in enumerate(sorted(archived.items()), 1):
        dest = CONTENT / missing[k]
        url = f"{args.archive}/web/{ts}id_/{quote(original, safe=':/%?=&~+@')}"
        for attempt in range(4):
            try:
                save_web_image(get(url), dest)  # raises if it isn't really an image
                got += 1
                status = "recovered"
                break
            except urllib.error.HTTPError as e:
                if e.code in (429, 503):  # asked too fast: back off and retry
                    print("  (Wayback Machine says slow down; waiting 60 s)")
                    time.sleep(60)
                    continue
                status = f"failed ({e.code})"
            except Exception as e:
                status = f"failed ({e.__class__.__name__})"
                time.sleep(5)
                continue
            break
        else:
            pass
        if not status.startswith("recovered"):
            failed += 1
        print(f"  {i}/{len(archived)} {status}  {missing[k]}")
        time.sleep(args.pause)

    print(f"\nRecovered {got}; {len(missing) - got} CruiserSat photos still missing.")
    print("Run  python tools/missing_photos.py  for a checklist of the rest.")


if __name__ == "__main__":
    main()

