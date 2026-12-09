"""Read events from a website's events page. Uses the page's built-in event
data (schema.org JSON-LD) when it has it; otherwise Claude reads the page text."""
import hashlib
import json
import re
from datetime import datetime
from html.parser import HTMLParser

import requests

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; MelbourneMasalaBot/1.0; "
                         "community events listing)"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.links, self._skip = [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self._skip += 1
        if tag == "a":
            href = dict(attrs).get("href", "") or ""
            if href and not href.startswith(("#", "mailto:", "tel:", "javascript:")):
                self.links.append(href)
        if tag in ("p", "div", "li", "br", "h1", "h2", "h3", "h4", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip() + " ")


def fetch(url: str) -> str:
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.text


def page_text(html: str) -> str:
    p = _Text()
    p.feed(html)
    text = "".join(p.parts)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def links(html: str, base_url: str, contains: str):
    """Links on the same website whose address contains `contains`."""
    from urllib.parse import urljoin, urlparse
    p = _Text()
    p.feed(html)
    site = urlparse(base_url).netloc.replace("www.", "")
    out = []
    for href in p.links:
        full = urljoin(base_url, href).split("#")[0]
        if urlparse(full).netloc.replace("www.", "") != site:
            continue
        if contains.lower() in full.lower() and full.rstrip("/") != base_url.rstrip("/") \
                and full not in out:
            out.append(full)
    return out


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _walk(node):
    if isinstance(node, list):
        for n in node:
            yield from _walk(n)
    elif isinstance(node, dict):
        yield node
        for key in ("@graph", "itemListElement", "item", "subEvent", "event"):
            if key in node:
                yield from _walk(node[key])


def _is_event(node):
    t = node.get("@type", "")
    types = t if isinstance(t, list) else [t]
    return any(isinstance(x, str) and x.endswith("Event") for x in types)


def _date_time(value: str):
    if not value:
        return "", ""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value[:10], ""
    if "T" not in value:
        return dt.date().isoformat(), ""
    return dt.date().isoformat(), dt.strftime("%-I:%M %p").lower().replace(":00 ", " ")


def json_ld_events(html: str):
    """Events described in the page's schema.org data, as plain dicts."""
    out = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        for node in _walk(data):
            if not _is_event(node) or not node.get("name"):
                continue
            day, time = _date_time(str(node.get("startDate", "")))
            loc = node.get("location") or {}
            loc = loc[0] if isinstance(loc, list) and loc else loc
            venue = ""
            if isinstance(loc, dict):
                addr = loc.get("address") or {}
                suburb = addr.get("addressLocality", "") if isinstance(addr, dict) else ""
                venue = ", ".join(x for x in [loc.get("name", ""), suburb] if x)
            offers = node.get("offers") or {}
            offers = offers[0] if isinstance(offers, list) and offers else offers
            price, url = "", node.get("url", "")
            if isinstance(offers, dict):
                p = offers.get("lowPrice") or offers.get("price")
                if p not in (None, ""):
                    try:
                        price = "Free" if float(p) == 0 else f"From ${float(p):,.0f}"
                    except (TypeError, ValueError):
                        price = str(p)
                url = offers.get("url") or url
            desc = re.sub(r"<[^>]+>", " ", str(node.get("description", "")))
            out.append({"title": str(node["name"]).strip(), "date": day, "time": time,
                        "venue": venue, "price": price, "ticket_url": url,
                        "details": " ".join(desc.split())[:300], "category": ""})
    return [e for e in out if re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["date"])]
