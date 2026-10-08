"""Pelican settings for local preview.  publishconf.py adds the live-site bits."""
import logging
import re
from datetime import date
from pathlib import Path
from urllib.parse import unquote

AUTHOR = "Pat"
SITENAME = "Sailing Calista"
SITESUBTITLE = "Peggy & Pat's Sailing Adventures"
SITEURL = ""

PATH = "content"
ARTICLE_PATHS = ["posts"]
PAGE_PATHS = ["pages"]
TIMEZONE = "America/Los_Angeles"
DEFAULT_LANG = "en"
DEFAULT_DATE_FORMAT = "%B %-d, %Y"

THEME = "theme"

# Keep the same addresses the WordPress site used, e.g. /nz-mail-boxes/
ARTICLE_URL = "{slug}/"
ARTICLE_SAVE_AS = "{slug}/index.html"
PAGE_URL = "{slug}/"
PAGE_SAVE_AS = "{slug}/index.html"
CATEGORY_URL = "category/{slug}/"
CATEGORY_SAVE_AS = "category/{slug}/index.html"
ARCHIVES_URL = "archive/"
ARCHIVES_SAVE_AS = "archive/index.html"
DRAFT_URL = "drafts/{slug}/"
DRAFT_SAVE_AS = "drafts/{slug}/index.html"

# Pages we don't need
TAG_SAVE_AS = TAGS_SAVE_AS = ""
AUTHOR_SAVE_AS = AUTHORS_SAVE_AS = ""
CATEGORIES_SAVE_AS = ""
DIRECT_TEMPLATES = ["index", "archives"]

# Home page = the blog, 10 posts per page, older posts at /page/2/ etc.
DEFAULT_PAGINATION = 10
PAGINATION_PATTERNS = (
    (1, "{url}", "{save_as}"),
    (2, "{base_name}/page/{number}/", "{base_name}/page/{number}/index.html"),
)

STATIC_PATHS = ["images", "extra/CNAME"]
EXTRA_PATH_METADATA = {"extra/CNAME": {"path": "CNAME"}}
TEMPLATE_PAGES = {"extra/404.html": "404.html"}
ARTICLE_EXCLUDES = PAGE_EXCLUDES = ["extra"]

# Main menu: pages in "Order", then Blog Posts
DISPLAY_PAGES_ON_MENU = False
DISPLAY_CATEGORIES_ON_MENU = False
PAGE_ORDER_BY = "order"

SUMMARY_MAX_LENGTH = 45

# No feeds while previewing
FEED_ALL_ATOM = None
CATEGORY_FEED_ATOM = None
TRANSLATION_FEED_ATOM = None
AUTHOR_FEED_ATOM = None
AUTHOR_FEED_RSS = None

MARKDOWN = {
    "extension_configs": {
        "markdown.extensions.extra": {},
        "markdown.extensions.meta": {},
    },
    "output_format": "html5",
}

COPYRIGHT_YEAR = date.today().year
HEADER_IMAGE = "images/2023/11/CalistaWide.jpg"


_CONTENT = Path(__file__).resolve().parent / "content"
_IMG_TAG = re.compile(r'<img[^>]+src="[^"]*?/(images/[^"]+)"[^>]*>(\s*<em>[^<]*</em>)?')


def _exists(rel):
    return (_CONTENT / unquote(rel)).is_file()


def first_image(html):
    """URL of the first photo in a post, used as its thumbnail on the home page."""
    for m in re.finditer(r'<img[^>]+src="([^"]*?/(images/[^"]+))"', html or ""):
        if _exists(m.group(2)):
            return m.group(1)
    return ""


def lazy_images(html):
    """Let the browser load photos as the reader scrolls, and leave out any
    photo that isn't in content/images yet (with its caption), so readers
    never see a broken-image icon. Add the photo later and it reappears."""
    html = _IMG_TAG.sub(lambda m: m.group(0) if _exists(m.group(1)) else "", html or "")
    html = re.sub(r"<p>\s*</p>", "", html)
    return re.sub(r"<img(?![^>]*loading=)", '<img loading="lazy"', html)


JINJA_FILTERS = {"first_image": first_image, "lazy_images": lazy_images}

# Quiet the warnings that only mean "a photo hasn't been added yet" or
# "a photo has no description". Run  python tools/missing_photos.py  instead.
LOG_FILTER = [
    (logging.WARNING, "Empty alt attribute for image %s in %s"),
    (logging.WARNING, "Other images have empty alt attributes"),
    (logging.WARNING, "Cannot get modification stamp for %s\n\t%s"),
    (logging.WARNING, "Unable to find '%s', skipping url replacement."),
]
