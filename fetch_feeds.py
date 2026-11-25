#!/usr/bin/env python3
"""
Standby Watch feed collector. No AI, no API keys, no paid services.

Reads feeds.json, pulls each sector's Google News search feed plus any
official RSS/Atom feeds listed for it, and writes docs/data/feed.json
for the dashboard to display.

    python3 fetch_feeds.py
    python3 fetch_feeds.py --config feeds.json --out docs/data/feed.json
"""
import argparse
import json
import re
import sys
import time
import html
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote_plus, urlparse

try:  # safer XML parsing if available (the GitHub workflow installs it)
    from defusedxml import ElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET

UA = "StandbyWatch/1.0 (personal RSS reader)"
MAX_BYTES = 5_000_000


def local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def child_text(el, name):
    for c in el:
        if local(c.tag) == name and (c.text or "").strip():
            return c.text.strip()
    return ""


def strip_html(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def parse_date(s):
    if not s:
        return None
    s = s.strip()
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        d = None
    if d is None:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def safe_link(u):
    u = (u or "").strip()
    return u if urlparse(u).scheme in ("http", "https") else ""


def parse_feed(data):
    """Return a list of {title, link, date, summary, source} from RSS or Atom bytes."""
    root = ET.fromstring(data)
    items = []
    for el in root.iter():
        kind = local(el.tag)
        if kind not in ("item", "entry"):
            continue
        title = strip_html(child_text(el, "title"))
        link = ""
        if kind == "item":
            link = child_text(el, "link") or child_text(el, "guid")
        else:
            for c in el:
                if local(c.tag) == "link":
                    if c.get("rel", "alternate") == "alternate" and c.get("href"):
                        link = c.get("href")
                        break
        date = parse_date(
            child_text(el, "pubDate") or child_text(el, "published")
            or child_text(el, "updated") or child_text(el, "date")
        )
        summary = strip_html(
            child_text(el, "description") or child_text(el, "summary") or child_text(el, "content")
        )
        source = child_text(el, "source")
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3].rstrip()
        link = safe_link(link)
        if not title or not link:
            continue
        items.append({
            "title": title,
            "link": link,
            "date": date.isoformat() if date else None,
            "summary": summary[:220],
            "source": source,
        })
    return items


def fetch(url, tries=2):
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return r.read(MAX_BYTES)
        except Exception as e:  # network errors, HTTP errors, timeouts
            last = e
            time.sleep(2 + attempt * 2)
    raise last


def norm_title(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())[:80]


def news_url(query, settings):
    q = quote_plus(f"{query} when:{settings['google_news_window']}")
    return f"https://news.google.com/rss/search?q={q}&{settings['google_news_edition']}"


def host(url):
    return urlparse(url).netloc.replace("www.", "")


def run(config_path, out_path, workers=4):
    cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
    st = cfg["settings"]
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=st["max_age_days"])

    previous = {}
    if Path(out_path).exists():
        try:
            prev = json.loads(Path(out_path).read_text(encoding="utf-8"))
            previous = {s["id"]: s for s in prev.get("sectors", [])}
        except Exception:
            pass

    tasks = []  # (sector_id, url, kind)
    for s in cfg["sectors"]:
        if s.get("news_query"):
            tasks.append((s["id"], news_url(s["news_query"], st), "news"))
        for u in s.get("feeds", []):
            tasks.append((s["id"], u, "feed"))

    def work(task):
        sid, url, kind = task
        try:
            if kind == "news":
                time.sleep(0.4)  # be polite to Google News
            items = parse_feed(fetch(url))
            for it in items:
                if not it["source"]:
                    it["source"] = host(url)
            return sid, url, kind, items, ""
        except Exception as e:
            return sid, url, kind, [], f"{type(e).__name__}: {e}"[:160]

    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(work, tasks))

    by_sector, health = {}, []
    for sid, url, kind, items, err in results:
        by_sector.setdefault(sid, []).extend(items)
        health.append({"sector": sid, "kind": kind, "url": url, "ok": not err, "count": len(items), "error": err})

    sectors_out = []
    for s in cfg["sectors"]:
        seen, keep = set(), []
        for it in by_sector.get(s["id"], []):
            d = parse_date(it["date"]) if it["date"] else None
            if d and d < cutoff:
                continue
            key = norm_title(it["title"])
            if key in seen:
                continue
            seen.add(key)
            keep.append(it)
        keep.sort(key=lambda i: i["date"] or "", reverse=True)
        keep = keep[: st["max_items_per_sector"]]

        stale = False
        if not keep and previous.get(s["id"], {}).get("items"):
            keep = previous[s["id"]]["items"]  # all feeds failed: keep last good data
            stale = True
        sectors_out.append({
            "id": s["id"], "group": s["group"], "tag": s["tag"], "label": s["label"],
            "items": keep, "stale": stale,
        })

    out = {
        "generated": now.isoformat(),
        "groups": cfg["groups"],
        "sectors": sectors_out,
        "health": health,
    }
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(out_path) + ".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(out_path)

    ok = sum(1 for h in health if h["ok"])
    n = sum(len(s["items"]) for s in sectors_out)
    print(f"{n} items across {len(sectors_out)} sectors; {ok}/{len(health)} feeds ok")
    for h in health:
        if not h["ok"]:
            print(f"  FAILED [{h['sector']}] {h['url']}  {h['error']}", file=sys.stderr)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="feeds.json")
    ap.add_argument("--out", default="docs/data/feed.json")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    run(a.config, a.out, a.workers)
