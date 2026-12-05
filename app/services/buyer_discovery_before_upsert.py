"""SmartAgri targeted public-source buyer discovery.

Searches for agricultural procurement opportunities and potential buyers.
Public search results are leads, NOT confirmed purchasing requests.
"""

from datetime import datetime, timezone, timedelta
from urllib.parse import quote_plus
import re
import xml.etree.ElementTree as ET

import requests


CROPS = [
    "Maize", "Sorghum", "Pearl Millet", "Finger Millet",
    "Groundnuts", "Cowpeas", "Soybeans", "Sunflower", "Bambara Nuts",
]

SEARCH_CATEGORIES = {
    "Procurement Notice": [
        '"{crop}" procurement notice Africa',
        '"{crop}" tender purchase Zimbabwe OR Zambia OR Africa',
        '"{crop}" seeking suppliers grain purchase',
    ],
    "Importer": [
        '"{crop}" importer Africa agricultural commodities',
        '"{crop}" importers Zimbabwe Zambia South Africa',
    ],
    "Processor": [
        '"{crop}" grain miller processor purchasing Africa',
        '"{crop}" food processing company procurement Africa',
        '"{crop}" stockfeed manufacturer raw material purchasing',
    ],
    "Commodity Trader": [
        '"{crop}" grain trader commodity buyer Africa',
        '"{crop}" wholesale agricultural buyer Africa',
    ],
}

FEED_URL = (
    "https://news.google.com/rss/search?q={query}"
    "&hl=en&gl=US&ceid=US:en"
)

BUYING_TERMS = [
    "procurement", "tender", "seeking suppliers",
    "request for quotation", "request for proposals",
    "purchase", "purchasing", "buying", "requires suppliers",
    "supply contract", "invitation to bid",
]

BUYER_TERMS = [
    "importer", "millers", "miller", "processor",
    "manufacturer", "grain trader", "commodity trader",
    "wholesaler", "feed manufacturer", "food company",
]

GENERAL_NEWS_TERMS = [
    "forecast", "outlook", "production forecast",
    "harvest forecast", "weather", "drought",
    "prices rise", "prices fall", "market outlook",
    "export ban", "import statistics",
]

REGION_TERMS = [
    "zimbabwe", "zambia", "south africa", "botswana",
    "mozambique", "malawi", "namibia", "africa",
]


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

    return (
        (node.text or "").strip()
        if node is not None
        else ""
    )


def _clean_html(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", value).strip()


def _classify_lead(title, summary, category):
    text = f"{title} {summary}".lower()

    buying_matches = [
        term for term in BUYING_TERMS if term in text
    ]

    buyer_matches = [
        term for term in BUYER_TERMS if term in text
    ]

    general_matches = [
        term for term in GENERAL_NEWS_TERMS if term in text
    ]

    region_matches = [
        term for term in REGION_TERMS if term in text
    ]

    score = 0

    score += min(len(buying_matches) * 3, 9)
    score += min(len(buyer_matches) * 2, 6)
    score += min(len(region_matches), 2)

    if category == "Procurement Notice" and buying_matches:
        score += 3

    if general_matches and not buying_matches:
        score -= 3

    if buying_matches:
        classification = "Possible procurement opportunity"

    elif buyer_matches:
        classification = "Potential buyer organisation"

    else:
        classification = "General market information"

    return {
        "classification": classification,
        "relevance_score": max(0, min(score, 20)),
    }


def _freshness(published_at):
    if not published_at:
        return "Publication date unknown"

    try:
        from email.utils import parsedate_to_datetime

        published = parsedate_to_datetime(published_at)

        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)

        age = datetime.now(timezone.utc) - published

        if age <= timedelta(days=30):
            return "Recent"

        if age <= timedelta(days=180):
            return "Older"

        return "Outdated"

    except (TypeError, ValueError, OverflowError):
        return "Publication date unknown"


def discover_buyer_leads(db, crops=None, max_per_query=10, timeout=15):
    """Discover and store source-backed public agricultural leads."""

    _ensure_table(db)

    selected = [
        crop for crop in (crops or CROPS)
        if crop in CROPS
    ]

    if not selected:
        selected = CROPS

    session = requests.Session()

    session.headers.update({
        "User-Agent": "SmartAgriMarketResearch/2.0"
    })

    inserted = 0
    duplicates = 0
    checked = 0
    errors = []

    category_counts = {}

    now = datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    )

    for crop in selected:

        for category, patterns in SEARCH_CATEGORIES.items():

            for pattern in patterns:

                query = pattern.format(crop=crop)

                url = FEED_URL.format(
                    query=quote_plus(query)
                )

                try:

                    response = session.get(
                        url,
                        timeout=timeout
                    )

                    response.raise_for_status()

                    root = ET.fromstring(response.content)

                    for item in root.findall(".//item")[:max_per_query]:

                        title = _text(item, "title")
                        link = _text(item, "link")

                        summary = _clean_html(
                            _text(item, "description")
                        )

                        published = _text(item, "pubDate")
                        source_name = _text(item, "source")

                        if not title or not link:
                            continue

                        checked += 1

                        analysis = _classify_lead(
                            title,
                            summary,
                            category
                        )

                        freshness = _freshness(published)

                        # Store classification in summary while preserving
                        # the original database structure.
                        enriched_summary = (
                            f"Discovery category: {category}. "
                            f"Classification: {analysis['classification']}. "
                            f"Relevance score: "
                            f"{analysis['relevance_score']}/20. "
                            f"Freshness: {freshness}. "
                            f"Verification: Unverified public-source lead. "
                            f"Original summary: {summary}"
                        )

                        cursor = db.execute("""
                            INSERT OR IGNORE INTO buyer_discovery_leads
                            (
                                crop_name,
                                title,
                                summary,
                                source_name,
                                source_url,
                                published_at,
                                discovered_at,
                                status
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, 'Needs review')
                        """, (
                            crop,
                            title,
                            enriched_summary,
                            source_name,
                            link,
                            published,
                            now
                        ))

                        if cursor.rowcount:

                            inserted += 1

                            category_counts[category] = (
                                category_counts.get(category, 0) + 1
                            )

                        else:
                            duplicates += 1

                except (
                    requests.RequestException,
                    ET.ParseError,
                    ValueError
                ) as exc:

                    errors.append(
                        f"{crop} / {category}: "
                        f"{type(exc).__name__}: {exc}"
                    )

    db.commit()

    return {
        "crops_scanned": len(selected),
        "items_checked": checked,
        "new_leads": inserted,
        "duplicates_skipped": duplicates,
        "category_counts": category_counts,
        "errors": errors,
        "checked_at": now,
    }


def get_buyer_discovery_leads(db, crop_name=None, limit=100):

    _ensure_table(db)

    if crop_name:

        return db.execute("""
            SELECT * FROM buyer_discovery_leads
            WHERE crop_name = ?
            ORDER BY discovered_at DESC, id DESC
            LIMIT ?
        """, (
            crop_name,
            int(limit)
        )).fetchall()

    return db.execute("""
        SELECT * FROM buyer_discovery_leads
        ORDER BY discovered_at DESC, id DESC
        LIMIT ?
    """, (
        int(limit)
    )).fetchall()


def update_discovery_lead_status(db, lead_id, status):

    allowed = {
        "Needs review",
        "Potential buyer",
        "Not relevant"
    }

    if status not in allowed:
        raise ValueError("Invalid discovery lead status.")

    _ensure_table(db)

    db.execute(
        """
        UPDATE buyer_discovery_leads
        SET status = ?
        WHERE id = ?
        """,
        (status, int(lead_id))
    )

    db.commit()