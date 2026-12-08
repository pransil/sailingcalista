# Sailing Calista

Peggy & Pat's sailing blog, rebuilt as a static site with
[Pelican](https://getpelican.com) and hosted free on GitHub Pages.
It was converted from the WordPress site on 2026-10-08.

```
content/
  posts/        one Markdown file per blog post (167 converted + 2 drafts)
  pages/        about-us.md, about-calista.md, diving-the-rainbow-reef.md
  images/       the photos (filled in by tools/fetch_images.py, see step 1)
theme/          the look of the site (HTML templates + one CSS file)
tools/
  fetch_images.py      one-time: download all the photos from the old site
  fetch_from_wayback.py  one-time: recover lost CruiserSat photos from archive.org
  missing_photos.py    checklist of photos still missing (missing_photos.html)
  match_photos.py      click-to-match the lost photos against your originals
  place_photo.py       put one of your originals in place of a missing photo
  new_post.py          start a new post and resize its photos
  convert_wordpress.py one-time: the WordPress → Markdown conversion (done)
image_manifest.csv     list of every photo the posts use, and where to get it
pelicanconf.py         site settings (local preview)
publishconf.py         extra settings for the live site
.github/workflows/deploy.yml   builds + publishes the site on every push
```

The addresses are the same as on WordPress (`/nz-mail-boxes/`,
`/about-calista/`, `/page/2/`, `/category/nz/`), so old links and Google
results keep working.

---

## One-time setup

### 0. Install Python packages (on your computer)

```bash
cd sailingcalista
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-tools.txt
```

### 1. Get the photos — do this BEFORE you cancel the WordPress hosting

```bash
python tools/fetch_images.py
```

This downloads the 1,465 photos the posts use and shrinks each one to
1,600 px on the long side. Expect about 200–400 MB in total. The script is
safe to re-run, and it skips photos you already have.

* About 970 photos come from `sailingcalista.net/wp-content/uploads`.
  The script asks for the full-size original first and falls back to the
  1024 px copy the old site displayed.
* **About 490 photos in the 2020–2023 posts were never on your WordPress
  site.** They were stored by CruiserSat
  (`s3-us-west-2.amazonaws.com/cruisersat.net/...`), which has shut down, so
  they are already broken on the WordPress site and `fetch_images.py` will
  report them as FAILED. To recover them:
  1. `python tools/fetch_from_wayback.py` asks the Internet Archive's
     Wayback Machine for saved copies. It is slow on purpose, roughly 20–40
     minutes.
  2. `python tools/missing_photos.py` writes `missing_photos.html`, a
     checklist of what's still missing. It is grouped by post, with each
     photo's date, caption and the text just before it.
  3. Find each one in your own originals and put it in place:
     `python tools/place_photo.py cruisersat/101157756.jpg ~/Pictures/IMG_2041.JPG`

  Until a photo is found, the site leaves it and its caption out, so
  readers never see a broken-image icon. It shows up as soon as you add it.
* If you have a copy of WordPress's `wp-content/uploads` folder (from
  GoDaddy's File Manager or a backup), point the script at it. It will use
  those originals instead of downloading:
  `python tools/fetch_images.py --uploads-dir ~/Downloads/uploads`
* Anything that fails is listed in `fetch_failures.csv`. You can re-run the
  script, or drop a replacement photo into the listed path by hand.

### 2. Preview it on your computer

```bash
pelican --listen --autoreload
```

Then open <http://localhost:8000>. Drafts appear at `/drafts/<slug>/`.

### 3. Put it on GitHub

1. On github.com, create a new **public** repository, e.g. `sailingcalista`.
   On a free account, GitHub Pages only works with public repositories.
2. Push this folder:
   ```bash
   git init -b main
   git add .
   git commit -m "Sailing Calista, converted from WordPress"
   git remote add origin https://github.com/<your-username>/sailingcalista.git
   git push -u origin main
   ```
3. In the repo, go to **Settings → Pages → Build and deployment → Source:
   GitHub Actions**.
4. Open the **Actions** tab and wait for "Build and publish site" to turn
   green. It takes about 2 minutes. The site is now live at
   `https://<your-username>.github.io/sailingcalista/`. Check it there
   before touching the domain.

### 4. Point sailingcalista.net at it

1. Recommended first: verify the domain in your GitHub account
   (**your profile → Settings → Pages → Add a domain**). GitHub suggests
   this so no one else can claim the domain for their own Pages site.
2. In the repo, go to **Settings → Pages → Custom domain**, enter
   `sailingcalista.net`, and save.
3. Where your domain's DNS is managed (GoDaddy today), replace the existing
   `@` A records with these four GitHub Pages addresses:
   ```
   A     @     185.199.108.153
   A     @     185.199.109.153
   A     @     185.199.110.153
   A     @     185.199.111.153
   CNAME www   <your-username>.github.io
   ```
   GitHub's own instructions for this are in their docs under
   "Managing a custom domain for your GitHub Pages site".
4. Wait for DNS to update. This can take minutes to a few hours. Then tick
   **Enforce HTTPS** on the Pages settings page.
5. Re-run the workflow (**Actions → Build and publish site → Run
   workflow**) so all links use `https://sailingcalista.net`.
6. When everything looks right, cancel the WordPress *hosting*. Keep the
   *domain registration*. If you want it cheaper, transfer the domain to
   another registrar (e.g. Cloudflare, about $12/yr for .net). First unlock
   it at GoDaddy and get the transfer code.

---

## Restoring the lost photos (2020–2022 posts)

About 490 photos from 76 posts (Oct 2020 – Jun 2022) were lost when
CruiserSat shut down, and the Internet Archive doesn't have copies. Until
each one is put back, the site simply leaves it out.

**1. Export your originals for 15 Oct 2020 – 15 Jun 2022**

*Apple Photos* (most of the underwater shots):
1. **File → New Smart Album**. Set the condition **Date Captured — is in
   the range — 10/15/2020 to 6/15/2022**, then click OK.
2. Open the album and select all (⌘A).
3. Choose **File → Export → Export Unmodified Originals…** and save into
   a new folder, e.g. `~/CalistaOriginals/apple`. This keeps each photo's
   original date. If "Optimize Mac Storage" is on in iCloud, Photos
   downloads the originals first, which can take a while.
4. Many iPhone originals are HEIC files. Install support for them:
   `pip3 install pillow-heif`

*Google Photos* (most of the rest):
1. Go to <https://takeout.google.com> and click **Deselect all**. Tick
   **Google Photos** only.
2. Click **All photo albums included** and choose just the year folders,
   "Photos from 2020", "Photos from 2021" and "Photos from 2022".
3. Choose **Next → Export once → .zip**, then **Create export**. Google
   emails you when it's ready (this can take hours).
4. Download the zip(s) and unzip into e.g. `~/CalistaOriginals/google`.
   Keep the `.json` files: they hold each photo's date.

**2. Match them**

```bash
python3 tools/match_photos.py ~/CalistaOriginals/apple ~/CalistaOriginals/google
```

Your browser opens a page with a post's text on the left, with a box where
each lost photo was (plus its caption), and your photos from around that
post's date on the right. Click a box, then click the photo. It is saved
right away, and the next empty box is selected. Tips:

* Use ◀ ▶ or the list at the top to move between posts.
* Widen "days before / after" if a photo isn't there. Underwater cameras
  often have their clock set wrong.
* "all sources" can be narrowed to just `apple` or just `google`.
* 🔍 enlarges a photo. **Remove** undoes a match.
* Stop any time with Ctrl-C in Terminal. Your progress is kept.

**3. Publish what you matched**

```bash
git add . && git commit -m "Restore photos" && git push
```

## Writing a new post

### Option A — on your computer (easiest with lots of photos)

```bash
python tools/new_post.py "Lake Brunner" ~/Pictures/NZ/*.jpg --category NZ
```

This creates `content/posts/2026-10-08-lake-brunner.md` with a line for each
photo, and copies the photos, already shrunk, into `content/images/2026/10/`.
Open the `.md` file and write the story around the photos. Preview it with
`pelican --listen --autoreload`, then publish:

```bash
git add .
git commit -m "New post: Lake Brunner"
git push
```

The site updates about 2 minutes later.

### Option B — in the browser on github.com

1. Shrink the photos first (phone and camera originals are 5–10 MB each).
2. In the repo, open `content/images/`, choose **Add file → Upload files**,
   and upload them into a folder like `2026/10/`. To create the folder,
   type `2026/10/` before the file names.
3. Open `content/posts/`, choose **Add file → Create new file**, and name it
   `2026-10-15-my-title.md`.
4. Commit. The site rebuilds by itself.

### What a post looks like

```markdown
Title: Lake Brunner
Date: 2026-10-15 09:00
Category: NZ
Slug: lake-brunner

First paragraph. It is also the preview on the home page.

![The Grey River]({static}/images/2026/10/GreymouthRiver.jpg)
*The Grey River near where it enters the Tasman Sea*

More text. Make **bold** or *italic* text, and links like
[this](https://www.newzealand.com).
```

* **Photo + caption:** an image line, then on the very next line the
  caption in `*asterisks*`. Leave out the caption line if you don't want one.
* **Slug** is the web address: `sailingcalista.net/lake-brunner/`.
* **Category** puts the post under "Browse by place" on the home page. Use
  the same spelling as before: `NZ`, `Fiji`, `Tonga`, `Cook Islands`,
  `French Polynesia`, …
* **Drafts:** add a line `Status: draft`. Draft posts are left off the live
  site, and you can still preview them locally. Delete the line to publish.
  Two WordPress drafts came across this way:
  `2025-06-18-lake-brunner.md` and `2024-02-24-back-on-calista-draft.md`.
* **Google Maps:** paste Google's "embed a map" `<iframe …>` code on its own
  line, wrapped in `<div class="embed">…</div>`. Several of the Tonga and
  Fiji posts show how.

## Editing the About pages

Edit `content/pages/about-us.md` or `about-calista.md` the same way.
The menu shows pages in `Order:` sequence, then "Blog Posts".
`diving-the-rainbow-reef.md` is still published at its old address but is
hidden from the menu (`Status: hidden`). Delete that line to show it.

## What changed from WordPress

* Removed: comments, subscribe/unsubscribe, the Gallery and Google Photos
  albums pages, and the Waymark maps (one map in "The Nada HaHa" post).
* Kept: all posts and dates, captions, categories, the Google "My Maps"
  embeds, and links to YouTube videos and Google Photos albums.
* New: "All posts by date" (`/archive/`), "Browse by place", and a feed
  for news readers at `/feed.xml`.

## Limits worth knowing

GitHub Pages recommends keeping the site under 1 GB, with a soft limit of
100 GB of traffic per month. At 1,600 px per photo, that is room for
thousands more photos. Always add photos with `new_post.py`, or shrink them
first. Don't commit full-size camera originals.
