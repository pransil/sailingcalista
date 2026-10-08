"""Settings for the live site (used by the GitHub Actions build)."""
import os
import sys

sys.path.append(os.curdir)
from pelicanconf import *  # noqa: E402,F401,F403

# GitHub Actions passes the real address in (the github.io preview address
# until the custom domain is set up, then https://sailingcalista.net).
SITEURL = os.environ.get("SITEURL", "https://sailingcalista.net").rstrip("/")
RELATIVE_URLS = False

# Drafts are never published
DRAFT_SAVE_AS = ""
DRAFT_PAGE_SAVE_AS = ""

# A feed so people can follow along in a news reader: /feed.xml
FEED_ALL_ATOM = "feed.xml"

DELETE_OUTPUT_DIRECTORY = True
