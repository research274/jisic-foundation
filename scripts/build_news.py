"""Build news.json for the JISIC Foundation website.

Runs daily on GitHub Actions. Collects headlines (title, source, date, link only)
from official and publisher RSS feeds, sorts them into three groups and merges
them with the previously published feed so the page keeps about 45 days of items.
"""
import json, re, sys, html, urllib.request
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
import xml.etree.ElementTree as ET

SITE = "https://research274.github.io/jisic-foundation/news.json"
FEEDS = [
    ("PIB, Government of India", "https://www.pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3&reg=3", "gov"),
    ("Inc42", "https://inc42.com/feed/", "news"),
    ("YourStory", "https://yourstory.com/feed", "news"),
]
GOV_KEEP = re.compile(r"start-?up|incubat|innovat|entrepreneur|DPIIT|MeitY|\bDST\b|BIRAC|NIDHI|Atal Innovation|seed fund|deep ?tech|MSME|research park|patent|hackathon", re.I)
CALL = re.compile(r"call for|applications? (?:open|invited)|invites? (?:applications|proposals|entries|startups)|apply (?:now|by|before)|last date|deadline|cohort|accelerator program|challenge|hackathon|grant scheme|seed fund scheme|nominations", re.I)
TN = re.compile(r"Tamil Nadu|Chennai|StartupTN|Coimbatore|Madurai|Tiruvallur", re.I)
UA = {"User-Agent": "Mozilla/5.0"}
KEEP_DAYS, MAX_ITEMS = 45, 90


def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


def text(el, tag):
    v = el.findtext(tag) or ""
    return html.unescape(re.sub(r"<[^>]+>", "", v)).strip()


def parse(source, data, kind):
    out = []
    root = ET.fromstring(data)
    for it in root.iter("item"):
        title, link = text(it, "title"), text(it, "link")
        if not title or not link.startswith("https://"):
            continue
        try:
            d = parsedate_to_datetime(text(it, "pubDate")).astimezone(timezone.utc)
        except Exception:
            d = datetime.now(timezone.utc)
        if kind == "gov" and not GOV_KEEP.search(title):
            continue
        cat = "calls" if CALL.search(title) else kind
        out.append({"title": title[:220], "link": link, "source": source, "date": d.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "cat": cat, "tn": bool(TN.search(title))})
    return out


MONTHS = {m: i for i, m in enumerate(["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"], 1)}
DATE = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9}),?\s*(20\d\d)", re.I)


def birac_calls():
    """Open calls from BIRAC's official Calls for Proposal page, with the last date from each title."""
    base = "https://birac.nic.in/"
    page = fetch(base + "cfp.php").decode("utf-8", "ignore")
    seg = page[page.find("Current Calls"):]
    today = datetime.now(timezone.utc).date()
    out = []
    for href, raw in re.findall(r'<a[^>]+href="(cfp_view\.php[^"]+)"[^>]*>(.*?)</a>', seg, re.S)[:25]:
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", raw))).strip(" .")
        m = DATE.search(title)
        if not m or m.group(2)[:3].lower() not in MONTHS:
            continue
        try:
            dl = datetime(int(m.group(3)), MONTHS[m.group(2)[:3].lower()], int(m.group(1))).date()
        except ValueError:
            continue
        if dl < today:
            continue
        out.append({"title": title[:220], "link": base + href.replace("&amp;", "&"), "source": "BIRAC (official)",
                    "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "cat": "calls", "deadline": dl.isoformat(), "tn": False})
    return out


def main(out_path):
    items, errors = [], []
    for source, url, kind in FEEDS:
        try:
            items += parse(source, fetch(url), kind)
        except Exception as e:  # one bad feed must not stop the build
            errors.append(f"{source}: {e}")
    try:
        calls = birac_calls()
    except Exception as e:
        calls = []
        errors.append(f"BIRAC calls: {e}")
    try:
        old = [o for o in json.loads(fetch(SITE)).get("items", []) if not o.get("deadline")]
    except Exception:
        old = []
    seen, merged = set(), []
    for it in items + old:
        k = it["link"]
        if k in seen:
            continue
        seen.add(k)
        merged.append(it)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    merged = sorted([m for m in merged if m["date"] >= cutoff], key=lambda m: m["date"], reverse=True)[:MAX_ITEMS]
    calls = sorted(calls, key=lambda c: c["deadline"])
    data = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "calls": calls, "items": merged, "errors": errors}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print(f"{len(calls)} open calls, {len(merged)} items, {len(errors)} feed errors", errors)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "news.json")
