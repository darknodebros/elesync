"""Check the public landing page.

Two checks share this file so CI, the tests and the Pages deployment agree:

* ``check_source`` -- the page stays self-contained (no scripts, no external
  resources; the only files it loads are its own demo video and poster) and
  links only to the official repository and approved advisory destinations.
  A download link to the latest release is required.
* ``verify`` -- the deployed HTML and content type match this source commit.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

OFFICIAL_REPO = "https://github.com/darknodebros/elesync"
DOWNLOAD_URL = f"{OFFICIAL_REPO}/releases/latest"

# Match the advisory's repository spelling without relaxing other URLs.
ADVISORY_REPO = "https://github.com/darknodebros/EleSync"
ADVISORY_LINKS = {
    f"{ADVISORY_REPO}/releases/latest",
    f"{ADVISORY_REPO}/blob/master/docs/security/CVE-2026-86001.md",
    f"{ADVISORY_REPO}/blob/master/SECURITY.md",
    "https://www.cve.org/CVERecord?id=CVE-2026-86001",
    "mailto:hello@elesync.dev",
}

# SignPath Foundation requires this attribution on every download page.
SIGNPATH_LINKS = {
    "https://signpath.io/",
    "https://signpath.org/",
}

# The only files the page may load: the demo video and its poster, served from
# this same site (pages.yml copies them next to index.html). Nothing external.
SITE_MEDIA = ("docs/media/elesync-demo.mp4", "docs/media/elesync-demo-poster.jpg")

# Link previews (X, LinkedIn, Discord, WhatsApp...) read <meta content=...>. The
# page loads none of it itself; any URL there must still be this site's own.
SITE_URL = "https://elesync.dev/"
SHARE_IMAGE = f"{SITE_URL}docs/media/elesync-demo-thumb.jpg"


def check_source(html: str) -> list[str]:
    """Return every problem with the landing page source (empty when fine)."""
    errors = []
    if "<script" in html.lower():
        errors.append("index.html must not contain scripts")
    attrs = re.findall(r"\b(?:src|poster|srcset)\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", html, re.I)
    loaded = [value.strip("\"'") for value in attrs]
    foreign = [value for value in loaded if value not in SITE_MEDIA]
    if foreign:
        errors.append(f"index.html may load only its own media {SITE_MEDIA}: {foreign}")
    meta_urls = re.findall(r'<meta\b[^>]*\bcontent\s*=\s*"(https?://[^"]*)"', html, re.I)
    off_site = [url for url in meta_urls if not url.startswith(SITE_URL)]
    if off_site:
        errors.append(f"index.html meta tags may point only at {SITE_URL}: {off_site}")
    if not re.search(rf'property="og:image"\s+content="{re.escape(SHARE_IMAGE)}"', html):
        errors.append(f"index.html must set og:image to {SHARE_IMAGE} for link previews")
    if re.search(r"<link\b", html, re.IGNORECASE):
        errors.append("index.html must not load stylesheets or other <link> resources")
    attrs = re.findall(r"\bhref\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", html, re.I)
    links = [value[1:-1] if value.startswith(("'", '"')) else value for value in attrs]
    # In-page anchors (#install) stay on this page, so they are not foreign links.
    stray = [
        link
        for link in links
        if link not in ADVISORY_LINKS
        and link not in SIGNPATH_LINKS
        and not re.match(rf"{re.escape(OFFICIAL_REPO)}(?:[/#]|$)", link)
        and not re.fullmatch(r"#[A-Za-z][\w-]*", link)
    ]
    if stray:
        errors.append(f"index.html contains unapproved links: {stray}")
    if DOWNLOAD_URL not in links:
        errors.append(f"index.html must link to the latest release: {DOWNLOAD_URL}")
    if "beta" not in html.lower():
        errors.append("index.html must say EleSync is in beta")
    return errors


def verify(body: bytes, raw_headers: str) -> None:
    if body != (ROOT / "index.html").read_bytes():
        raise ValueError("Deployed HTML does not match this source commit")
    headers: dict[str, str] = {}
    for line in raw_headers.splitlines():
        if line.startswith("HTTP/"):
            headers = {}
        elif ":" in line:
            name, value = line.split(":", 1)
            headers[name.lower()] = value.strip()
    if not headers.get("content-type", "").lower().startswith("text/html"):
        raise ValueError("Missing or unexpected deployed header: content-type")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-source", type=Path, metavar="HTML")
    parser.add_argument("--body", type=Path)
    parser.add_argument("--headers", type=Path)
    args = parser.parse_args()
    if args.check_source:
        errors = check_source(args.check_source.read_text(encoding="utf-8"))
        if errors:
            raise SystemExit("\n".join(errors))
        print("Landing page OK: self-contained, only approved links.")
        return
    if not (args.body and args.headers):
        parser.error("--body and --headers are required unless --check-source is given")
    verify(args.body.read_bytes(), args.headers.read_text())
    print("Site HTML and content type match this source commit.")


if __name__ == "__main__":
    main()
