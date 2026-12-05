"""Public-source buyer and agricultural trade lead discovery for SmartAgri.

This module stores source-backed leads separately from confirmed buyers.
A news/search result is NOT proof of active purchasing demand.
"""
from datetime import datetime, timezone
from urllib.parse import quote_plus
import re
import xml.etree.ElementTree as ET

import requests


CROPS = [
    "Maize", "Sorghum", "Pearl Millet", "Finger Millet",
    "Groundnuts", "Cowpeas", "Soybeans", "Sunflower", "Bambara Nuts",
]

# Google News RSS is used as a discovery aggregator. Results link to original
# publishers; they must be reviewed before becoming buyer records.
SEARCH_TERMS = [
    '"{crop}" buyer OR importer OR processor Africa',
    '"{crop}" buying OR procurement OR tender Africa',
    '"{crop}" buyers Zimbabwe OR Zambia OR South Africa',
]

FEED_URL = (
    "https://news.google.com/rss/search?q={query}"
    "&hl=en&gl=US&ceid=US:en"
)


def _ensure_table(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS buyer_discovery_leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            crop_name TEXT NOT NULL,
            title TEXT NOT NULL,
            summary TEXT,
            source_name TEXT,
            source_url TEXT NOT NULL UNIQUE,
            published_at TEXT,
            discovered_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Needs review'
        )
    """)
    db.execute("""
        CREATE INDEX IF NOT EXISTS idx_discovery_crop
        ON buyer_discovery_leads(crop_name, discovered_at)
    """)
    db.commit()


def _text(element, tag):
    node = element.find(tag)
    return (node.text or "").strip() if node is not None else ""


def _clean_html(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", value).strip()


def discover_buyer_leads(db, crops=None, max_per_query=10, timeout=15):
    """Fetch public RSS search results and save source-backed leads.

    Returns counts. Does not create or verify buyer records.
    """
    _ensure_table(db)
    selected = [c for c in (crops or CROPS) if c in CROPS]
    if not selected:
        selected = CROPS

    session = requests.Session()
    session.headers.update({
        "User-Agent": "SmartAgriMarketResearch/1.0 (public RSS reader)"
    })

    inserted = 0
    duplicates = 0
    errors = []
    checked = 0
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    for crop in selected:
        # One broad query per crop keeps the scan reasonably quick.
        query = f'"{crop}" (buyer OR importer OR processor OR procurement) (Africa OR Zimbabwe OR Zambia)'
        url = FEED_URL.format(query=quote_plus(query))
        try:
            response = session.get(url, timeout=timeout)
            response.raise_for_status()
            root = ET.fromstring(response.content)
            for item in root.findall(".//item")[:max_per_query]:
                title = _text(item, "title")
                link = _text(item, "link")
                summary = _clean_html(_text(item, "description"))
                published = _text(item, "pubDate")
                source_name = _text(item, "source")
                if not title or not link:
                    continue
                checked += 1
                cursor = db.execute("""
                    INSERT OR IGNORE INTO buyer_discovery_leads
                    (crop_name,title,summary,source_name,source_url,published_at,discovered_at,status)
                    VALUES (?,?,?,?,?,?,?,'Needs review')
                """, (crop, title, summary, source_name, link, published, now))
                if cursor.rowcount:
                    inserted += 1
                else:
                    duplicates += 1
        except (requests.RequestException, ET.ParseError, ValueError) as exc:
            errors.append(f"{crop}: {type(exc).__name__}: {exc}")

    db.commit()
    return {
        "crops_scanned": len(selected),
        "items_checked": checked,
        "new_leads": inserted,
        "duplicates_skipped": duplicates,
        "errors": errors,
        "checked_at": now,
    }


def get_buyer_discovery_leads(db, crop_name=None, limit=100):
    _ensure_table(db)
    if crop_name:
        return db.execute("""
            SELECT * FROM buyer_discovery_leads
            WHERE crop_name = ?
            ORDER BY discovered_at DESC, id DESC LIMIT ?
        """, (crop_name, int(limit))).fetchall()
    return db.execute("""
        SELECT * FROM buyer_discovery_leads
        ORDER BY discovered_at DESC, id DESC LIMIT ?
    """, (int(limit),)).fetchall()


def update_discovery_lead_status(db, lead_id, status):
    allowed = {"Needs review", "Potential buyer", "Not relevant"}
    if status not in allowed:
        raise ValueError("Invalid discovery lead status.")
    _ensure_table(db)
    db.execute(
        "UPDATE buyer_discovery_leads SET status=? WHERE id=?",
        (status, int(lead_id))
    )
    db.commit()
