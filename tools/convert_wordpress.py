#!/usr/bin/env python3
"""Convert a WordPress WXR export of SailingCalista.net into Pelican Markdown.

Usage:
    python tools/convert_wordpress.py path/to/sailingcalista.WordPress.xml

Writes:
    content/posts/*.md        one file per blog post (published + drafts)
    content/pages/*.md        About Us, About Calista, Diving The Rainbow Reef
    image_manifest.csv        every image the content uses, with download URLs
                              (used by tools/fetch_images.py)

This is a one-time migration tool. It is kept in the repo for reference;
re-running it overwrites the converted posts.
"""
import csv
import html
import json
import re
import sys
import textwrap
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from markdownify import MarkdownConverter

ROOT = Path(__file__).resolve().parent.parent
NS = {
    "wp": "http://wordpress.org/export/1.2/",
    "content": "http://purl.org/rss/1.0/modules/content/",
    "excerpt": "http://wordpress.org/export/1.2/excerpt/",
    "dc": "http://purl.org/dc/elements/1.1/",
}
SITE = "https://sailingcalista.net"
PAGES_TO_KEEP = {"about-us", "about-calista", "diving-the-rainbow-reef"}
IMAGE_MAX_SIDE = 1600  # informational; resizing happens in fetch_images.py


def text(item, tag):
    el = item.find(tag, NS)
    return el.text if el is not None and el.text is not None else ""


def slugify(s):
    s = html.unescape(s).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-") or "untitled"


# --------------------------------------------------------------------------
# Image mapping: remote URL -> local path under content/images/
# --------------------------------------------------------------------------
class ImageMap:
    def __init__(self, attachments_by_url):
        self.attachments_by_url = attachments_by_url  # attachment_url set
        self.entries = {}  # local_path -> list of candidate URLs

    def local_for(self, url):
        """Return the site-relative path (images/...) for a remote image URL,
        recording the download candidates. Returns None for non-images."""
        url = html.unescape(url.strip())
        p = urlparse(url)
        if p.netloc.endswith("sailingcalista.net") and "/wp-content/uploads/" in p.path:
            rel = unquote(p.path.split("/wp-content/uploads/", 1)[1])  # 2025/06/Frog-1024x768.jpg
            folder, name = rel.rsplit("/", 1)
            stem, ext = name.rsplit(".", 1)
            base = re.sub(r"-\d+x\d+$", "", stem)  # drop WordPress size suffix
            safe = re.sub(r"[^A-Za-z0-9._-]+", "-", base)
            local = f"images/{folder}/{safe}.{ext.lower()}"
            prefix = f"{SITE}/wp-content/uploads/{folder}/"
            cands = [prefix + f"{base}.{ext}"]           # full-size original
            if base.endswith("-scaled"):
                cands.append(prefix + f"{base[:-7]}.{ext}")
            else:
                cands.append(prefix + f"{base}-scaled.{ext}")
            cands.append(url)                             # the size the old site showed
            self._add(local, cands, f"{folder}/{base}.{ext}")
            return local
        if p.netloc.startswith("s3-us-west-2.amazonaws.com") and "/cruisersat.net/" in p.path:
            key = unquote(p.path).rsplit("-", 1)[-1]
            key = re.sub(r"[^A-Za-z0-9]+", "_", key).strip("_")
            local = f"images/cruisersat/{key}.jpg"
            self._add(local, [url], "")
            return local
        if p.netloc.endswith("googleusercontent.com"):
            key = re.sub(r"[^A-Za-z0-9]+", "", p.path)[-16:]
            local = f"images/google/{key}.jpg"
            self._add(local, [url], "")
            return local
        return None

    def _add(self, local, cands, uploads_rel):
        e = self.entries.setdefault(local, {"urls": [], "uploads_rel": uploads_rel})
        for c in cands:
            c = quote(c, safe=":/%?=&~+@")  # spaces etc. -> %20 so the list stays space-separated
            if c not in e["urls"]:
                e["urls"].append(c)

    def write(self, path):
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["local_path", "uploads_relative_path", "urls"])
            for local in sorted(self.entries):
                e = self.entries[local]
                w.writerow([local, e["uploads_rel"], " ".join(e["urls"])])


# --------------------------------------------------------------------------
# HTML clean-up (WordPress block markup -> simple HTML) and Markdown output
# --------------------------------------------------------------------------
class Converter(MarkdownConverter):
    """markdownify with figure/caption and iframe handling."""

    def convert_figure(self, el, text, parent_tags=None, **kw):
        return "\n\n" + text.strip() + "\n\n"

    def convert_img(self, el, text, parent_tags=None, **kw):
        src = el.get("src", "")
        cap = el.get("data-caption", "")
        alt = (el.get("alt") or cap or "").replace("[", "(").replace("]", ")")
        out = f"![{alt}]({src})"
        if cap:
            out += f"\n*{cap}*"
        return out

    def convert_figcaption(self, el, text, parent_tags=None, **kw):
        return ""  # folded into the img (see clean_html)

    def convert_iframe(self, el, text, parent_tags=None, **kw):
        return f'\n\n<div class="embed">{str(el)}</div>\n\n'

    def convert_table(self, el, text, parent_tags=None, **kw):
        return "\n\n" + str(el) + "\n\n"


def specs_table(pres):
    """About Calista: three side-by-side <pre> columns -> one HTML table."""
    for p in pres:
        for br in p.find_all("br"):
            br.replace_with("\n")
    cols = [p.get_text().split("\n") for p in pres]
    n = max(len(c) for c in cols)
    cols = [c + [""] * (n - len(c)) for c in cols]
    rows = []
    for label, value, unit in zip(*cols):
        label, value, unit = label.strip(), value.strip(), unit.strip()
        if not (label or value or unit):
            continue
        if label.endswith(":") and not value:
            rows.append(f'<tr class="group"><th colspan="3">{html.escape(label[:-1])}</th></tr>')
            continue
        rows.append(
            f"<tr><td>{html.escape(label)}</td><td class=\"num\">{html.escape(value)}</td>"
            f"<td>{html.escape(unit)}</td></tr>"
        )
    return '<table class="specs"><tbody>' + "".join(rows) + "</tbody></table>"


def clean_html(raw, imgmap, attachments_by_id, galleries, slug_to_file, notes):
    raw = raw or ""
    # Shortcodes ---------------------------------------------------------
    def gallery_sc(m):
        gid = m.group(1)
        imgs = galleries.get(gid, [])
        if not imgs:
            notes.append(f"gallery {gid} had no images")
        return "".join(f'<figure><img src="{u}" alt=""/></figure>' for u in imgs)

    raw = re.sub(r'\[gt3-gallery id="(\d+)"\]', gallery_sc, raw)
    raw = re.sub(
        r'\[embed-google-photos-album "([^"]+)"\]',
        lambda m: f'<p><a href="{m.group(1)}">View the photo album on Google Photos</a></p>',
        raw,
    )
    if re.search(r"\[Waymark[^\]]*\]", raw):
        notes.append("removed Waymark map")
    raw = re.sub(r"\[Waymark[^\]]*\]", "", raw)
    raw = re.sub(r"\[(sibwp_form|mc4wp_form|wp_travel_[a-z_]+)[^\]]*\]", "", raw)

    soup = BeautifulSoup(raw, "html.parser")
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()

    # About Calista spec sheet: columns of <pre>
    for cols in soup.select("div.wp-block-columns"):
        pres = cols.find_all("pre")
        if len(pres) == 3:
            cols.replace_with(BeautifulSoup(specs_table(pres), "html.parser"))

    # Images: point at local files, carry captions on the <img>
    for fig in soup.find_all("figure"):
        imgs = fig.find_all("img", recursive=False) or (
            [fig.find("img")] if fig.find("img") and not fig.find("figure") else []
        )
        cap = fig.find("figcaption", recursive=False)
        if cap and len(imgs) == 1:
            imgs[0]["data-caption"] = cap.get_text(" ", strip=True)
        if cap and not imgs:  # gallery-level caption
            cap.name = "p"
    for img in soup.find_all("img"):
        src = img.get("src", "")
        if not src:
            img.decompose()
            notes.append("dropped <img> with no src")
            continue
        local = imgmap.local_for(src)
        if local:
            img["src"] = "{static}/" + local
        else:
            notes.append(f"external image kept: {src[:80]}")
        for a in ("class", "style", "width", "height", "srcset", "sizes", "data-id", "data-imglink"):
            img.attrs.pop(a, None)
        # Unwrap <a> around images (links to the full-size file)
        if img.parent and img.parent.name == "a":
            img.parent.unwrap()

    # Cover blocks: keep the image and text
    for cover in soup.select("div.wp-block-cover"):
        for s in cover.select("span.wp-block-cover__background"):
            s.decompose()

    # Links
    for a in soup.find_all("a"):
        href = html.unescape(a.get("href", ""))
        m = re.match(r"https?://(?:www\.)?sailingcalista\.net/([a-z0-9-]+)/?$", href)
        if m and m.group(1) in slug_to_file:
            a["href"] = "{filename}" + slug_to_file[m.group(1)]
        elif m and m.group(1) == "comments":
            a.unwrap()  # the Comments page is not part of the new site
        elif m:
            a["href"] = "/" + m.group(1) + "/"
        elif re.fullmatch(r"[\w.+-]+@[\w-]+\.[\w.]+", href):
            a["href"] = "mailto:" + href
        elif href.startswith("http://-15.802621"):
            a["href"] = "https://www.google.com/maps?q=-15.802621,-146.151125"
        elif "/wp-content/uploads/" in href:
            local = imgmap.local_for(href)
            if local:
                a["href"] = "{static}/" + local

    # Drop empty paragraphs and leftover layout wrappers
    for p in soup.find_all("p"):
        if not p.get_text(strip=True) and not p.find(["img", "iframe", "a"]):
            p.decompose()
    for d in soup.find_all(["div", "ul", "span"]):
        if d.name == "div" and "embed" in (d.get("class") or []):
            continue
        cls = " ".join(d.get("class") or [])
        if d.name in ("div", "span") or "gallery" in cls:
            d.unwrap()
    for f in soup.find_all("figure"):
        if f.find("figure"):
            f.unwrap()
    for li in soup.select("li.coblocks-gallery--item"):
        li.unwrap()

    return soup


def to_markdown(soup):
    md = Converter(heading_style="ATX", bullets="-", escape_underscores=False,
                   escape_asterisks=False).convert_soup(soup)
    md = md.replace("\xa0", " ")
    md = re.sub(r"[ \t]+\n", "\n", md)
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip() + "\n"


def summary_from(soup, words=45):
    paras = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
    txt = " ".join(t for t in paras if t)
    w = txt.split()
    s = " ".join(w[:words])
    return (s + "…") if len(w) > words else s


def meta_block(d):
    lines = []
    for k, v in d.items():
        if v:
            v = str(v).replace("\n", " ").strip()
            lines.append(f"{k}: {v}")
    return "\n".join(lines) + "\n\n"


def main(xml_path):
    tree = ET.parse(xml_path)
    items = tree.getroot().find("channel").findall("item")

    attachments_by_id = {}
    for it in items:
        if text(it, "wp:post_type") == "attachment":
            attachments_by_id[text(it, "wp:post_id")] = text(it, "wp:attachment_url")

    galleries = {}
    for it in items:
        if text(it, "wp:post_type") == "gt3_gallery":
            for m in it.findall("wp:postmeta", NS):
                if text(m, "wp:meta_key") == "_cpt_gt3_gallery_images":
                    ids = [str(x["id"]) for x in json.loads(text(m, "wp:meta_value"))]
                    galleries[text(it, "wp:post_id")] = [
                        attachments_by_id[i] for i in ids if i in attachments_by_id
                    ]

    imgmap = ImageMap(set(attachments_by_id.values()))

    # First pass: decide filenames so internal links can use {filename}
    records = []
    used = {text(it, "wp:post_name") for it in items
            if text(it, "wp:post_type") == "post" and text(it, "wp:status") == "publish"}
    for it in items:
        ptype, status = text(it, "wp:post_type"), text(it, "wp:status")
        slug = text(it, "wp:post_name")
        title = html.unescape(text(it, "title")).strip()
        body = text(it, "content:encoded")
        if ptype == "post" and status in ("publish", "draft"):
            if status == "draft" and not body.strip():
                continue  # empty draft
            slug = slug or slugify(title)
            if status == "draft":
                slug = slug + "-draft" if slug in used else slug
                used.add(slug)
            date = text(it, "wp:post_date")[:10]
            records.append((it, "post", status, slug, title, f"/posts/{date}-{slug}.md"))
        elif ptype == "page" and status == "publish" and slug in PAGES_TO_KEEP:
            records.append((it, "page", status, slug, title, f"/pages/{slug}.md"))
    slug_to_file = {r[3]: r[5] for r in records if r[2] == "publish"}

    out_posts = ROOT / "content" / "posts"
    out_pages = ROOT / "content" / "pages"
    for d in (out_posts, out_pages):
        d.mkdir(parents=True, exist_ok=True)
        for f in d.glob("*.md"):
            f.unlink()

    report = []
    page_order = {"about-us": 1, "about-calista": 2, "diving-the-rainbow-reef": 3}
    for it, kind, status, slug, title, fname in records:
        notes = []
        soup = clean_html(text(it, "content:encoded"), imgmap, attachments_by_id,
                          galleries, slug_to_file, notes)
        first_img = soup.find("img", src=True)
        md = to_markdown(soup)
        cats = [c.text for c in it.findall("category") if c.get("domain") == "category"]
        tags = [c.text for c in it.findall("category") if c.get("domain") == "post_tag"]
        meta = {"Title": title.replace(":", " -") if kind == "page" else title}
        if kind == "post":
            meta.update({
                "Date": text(it, "wp:post_date")[:16],
                "Modified": text(it, "wp:post_modified")[:16],
                "Category": cats[0] if cats else "Uncategorized",
                "Tags": ", ".join(tags),
                "Slug": slug,
                "Author": text(it, "dc:creator").replace("sailingcalista", "Pat"),
                "Summary": summary_from(soup),
                "Status": "draft" if status == "draft" else "",
            })
        else:
            meta.update({"Slug": slug, "Order": page_order.get(slug, 9)})
            if slug == "diving-the-rainbow-reef":
                meta["Status"] = "hidden"  # published at its URL, not in the menu
        (ROOT / "content" / fname.lstrip("/")).write_text(meta_block(meta) + md, encoding="utf-8")
        if notes:
            report.append(f"{fname}: " + "; ".join(sorted(set(notes))))

    imgmap.write(ROOT / "image_manifest.csv")
    n_posts = sum(1 for r in records if r[1] == "post" and r[2] == "publish")
    n_drafts = sum(1 for r in records if r[2] == "draft")
    n_pages = sum(1 for r in records if r[1] == "page")
    print(f"posts: {n_posts}  drafts: {n_drafts}  pages: {n_pages}  images: {len(imgmap.entries)}")
    for line in report:
        print("  note:", line)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(textwrap.dedent(__doc__))
    main(sys.argv[1])
