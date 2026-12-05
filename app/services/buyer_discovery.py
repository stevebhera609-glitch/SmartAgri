"""
SmartAgri Global Buyer Discovery
--------------------------------
Discovers public agricultural trade signals from Google News RSS.

IMPORTANT:
- This module discovers articles/signals, NOT verified buyers.
- It never creates records in the buyers table.
- A human must review the original source and independently verify the organisation
  and procurement status before adding it as a buyer.
- No API key is required. Google News RSS is a public search feed, not a guaranteed
  commercial API; results, availability and coverage can change.
"""

from __future__ import annotations

import concurrent.futures
import html
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode

import requests


CROPS = [
    "Maize",
    "Sorghum",
    "Pearl Millet",
    "Finger Millet",
    "Groundnuts",
    "Cowpeas",
    "Soybeans",
    "Sunflower",
    "Bambara Nuts",
]

# Search synonyms improve discovery across countries and different trade vocabularies.
CROP_ALIASES = {
    "Maize": ['maize', 'corn', '"yellow maize"', '"white maize"'],
    "Sorghum": ['sorghum', '"sorghum grain"', '"red sorghum"'],
    "Pearl Millet": ['"pearl millet"', '"millet grain"', 'bajra'],
    "Finger Millet": ['"finger millet"', 'ragi', 'wimbi'],
    "Groundnuts": ['groundnuts', 'peanuts', '"peanut kernels"'],
    "Cowpeas": ['cowpeas', '"black-eyed peas"', '"black eyed beans"', 'niebe'],
    "Soybeans": [
    "soybean",
    "soybeans",
    "soya",
    '"soy bean"',
    '"soy beans"',
    '"soya beans"',
],
    "Sunflower": ['sunflower', '"sunflower seeds"', '"sunflower kernels"'],
    "Bambara Nuts": ['"Bambara nuts"', '"Bambara groundnuts"', '"Bambara beans"', '"Vigna subterranea"'],
}

# Broad global coverage. These terms are search hints, not claims that demand exists.
GLOBAL_MARKET_TERMS = (
    'Africa OR Asia OR Europe OR "Middle East" OR "North America" OR '
    "China OR India OR UAE OR Saudi OR Turkey OR Germany OR Netherlands OR "
    "United Kingdom OR Kenya OR Tanzania OR Zambia OR South Africa OR Nigeria"
)

BUYER_TERMS = (
    "buyer OR buyers OR importer OR importers OR processor OR processors OR "
    "trader OR traders OR wholesaler OR wholesalers OR manufacturer OR "
    "food company OR feed mill OR milling"
)

PROCUREMENT_TERMS = (
    'tender OR procurement OR RFQ OR "request for quotation" OR "request for bids" OR '
    '"invitation to tender" OR "seeking suppliers" OR "looking to buy" OR '
    '"purchase requirement" OR "import requirement" OR "buying requirement"'
)

ACTIVE_PROCUREMENT_TERMS = (
    "open tender",
    "invitation to tender",
    "request for quotation",
    "request for bids",
    "rfq",
    "seeking suppliers",
    "looking to buy",
    "purchase requirement",
    "import requirement",
    "procurement notice",
    "supply contract",
    "buying requirement",
    "required quantity",
)

BUYER_EVIDENCE_TERMS = (
    "importer",
    "imports",
    "processor",
    "processing",
    "trader",
    "trading",
    "wholesaler",
    "food manufacturer",
    "feed mill",
    "milling",
    "commodity buyer",
    "purchasing",
    "procurement",
)

LOW_RELEVANCE_TERMS = (
    "recipe",
    "weather forecast",
    "how to grow",
    "gardening",
    "stock price",
    "share price",
    "sports",
)

RSS_URL = "https://news.google.com/rss/search"
USER_AGENT = "SmartAgri-BuyerDiscovery/1.0 (public RSS reader)"
REQUEST_TIMEOUT = 12
MAX_WORKERS = 5
MAX_ITEMS_PER_CROP = 25


def _clean_text(value: str | None) -> str:
    """Remove HTML markup and normalise whitespace."""
    if not value:
        return ""
    value = html.unescape(value)
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _parse_published(value: str | None) -> str | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError):
        return None


def _make_query(crop_name: str) -> str:
    aliases = CROP_ALIASES.get(crop_name, [crop_name.lower()])
    crop_clause = " OR ".join(aliases)
    # One broad query per crop keeps scan time and external requests manageable.
    return (
        f"({crop_clause}) "
        f"({BUYER_TERMS} OR {PROCUREMENT_TERMS}) "
        f"({GLOBAL_MARKET_TERMS})"
    )


def _fetch_crop_feed(crop_name: str) -> tuple[str, list[dict], str | None]:
    query = _make_query(crop_name)
    params = {
        "q": query,
        "hl": "en",
        "gl": "US",
        "ceid": "US:en",
    }
    url = f"{RSS_URL}?{urlencode(params)}"
    try:
        response = requests.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        root = ET.fromstring(response.content)
        items = []
        for item in root.findall(".//item")[:MAX_ITEMS_PER_CROP]:
            title = _clean_text(item.findtext("title"))
            link = (item.findtext("link") or "").strip()
            description = _clean_text(item.findtext("description"))
            pub_date = _parse_published(item.findtext("pubDate"))
            source_node = item.find("source")
            source_name = _clean_text(source_node.text if source_node is not None else "")
            if title and link.startswith(("https://", "http://")):
                items.append({
                    "crop_name": crop_name,
                    "title": title,
                    "summary": description,
                    "source_name": source_name or "Google News RSS",
                    "source_url": link,
                    "published_at": pub_date,
                })
        return crop_name, items, None
    except (requests.RequestException, ET.ParseError, ValueError) as exc:
        return crop_name, [], f"{crop_name}: {type(exc).__name__}: {exc}"


def _classify_lead(
    title: str,
    summary: str,
    category: str | None = None,
    crop_name: str | None = None,
    published_at: str | None = None,
) -> dict:
    """
    Conservatively classify agricultural trade articles.

    An article mentioning a trader or processor is not proof of procurement.
    Explicit purchasing evidence is required for an active procurement signal.
    """

    from datetime import timedelta

    text = f"{title} {summary}".lower()

    # 1. Check whether the article actually relates to the selected crop.
    crop_relevant = True

    if crop_name in CROP_ALIASES:
        aliases = [
            alias.lower().replace('"', "")
            for alias in CROP_ALIASES[crop_name]
        ]
        crop_relevant = any(alias in text for alias in aliases)

    # 2. Explicit procurement evidence.
    active_terms = (
        "open tender",
        "invitation to tender",
        "request for quotation",
        "request for bids",
        "seeking suppliers",
        "looking to buy",
        "purchase requirement",
        "buying requirement",
        "required quantity",
        "procurement notice",
        "supplier wanted",
        "call for suppliers",
        "seeking bids",
    )

    active_hits = [term for term in active_terms if term in text]

    # 3. Evidence of an identifiable commercial organisation.
    organisation_terms = (
        "processing plant",
        "crushing plant",
        "feed mill",
        "grain miller",
        "grain millers",
        "food manufacturer",
        "food processing company",
        "agricultural processor",
        "grain processor",
        "commodity trading company",
        "grain trading company",
        "grain importer",
        "pulses importer",
        "soybean processor",
        "oilseed processor",
    )

    organisation_hits = [
        term for term in organisation_terms if term in text
    ]

    # 4. General buyer language is weaker evidence.
    buyer_terms = (
        "importer",
        "processor",
        "wholesaler",
        "commodity trader",
        "food manufacturer",
        "feed mill",
    )

    buyer_hits = [term for term in buyer_terms if term in text]

    # 5. Identify old articles.
    outdated = False

    if published_at:
        try:
            published = datetime.fromisoformat(
                published_at.replace("Z", "+00:00")
            )

            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)

            outdated = (
                datetime.now(timezone.utc) - published
                > timedelta(days=365)
            )
        except (ValueError, TypeError):
            pass

    # 6. Conservative classification.
    if not crop_relevant:
        classification = "Low relevance"

    elif any(
        term in text
        for term in (
            "recipe",
            "weather forecast",
            "how to grow",
            "gardening",
            "sports",
        )
    ):
        classification = "Low relevance"

    elif active_hits:
        classification = "Active procurement signal"

    elif organisation_hits:
        classification = "Potential buyer organisation"

    else:
        classification = "Market intelligence"

    # Old procurement articles must not appear as current opportunities.
    if outdated and classification == "Active procurement signal":
        classification = "Market intelligence"

    score = 0

    if classification == "Active procurement signal":
        score = 15 + min(5, len(active_hits))

    elif classification == "Potential buyer organisation":
        score = 8 + min(4, len(organisation_hits))

    elif classification == "Market intelligence":
        score = 2 if buyer_hits else 0

    if outdated:
        score = max(0, score - 4)

    return {
        "classification": classification,
        "score": min(20, score),
        "active_evidence": active_hits,
        "buyer_evidence": organisation_hits or buyer_hits,
        "crop_relevant": crop_relevant,
        "outdated": outdated,
    }


def _ensure_table(db) -> None:
    """Create the leads table if absent; add only missing compatible columns."""
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS buyer_discovery_leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            crop_name TEXT,
            title TEXT NOT NULL,
            summary TEXT,
            source_name TEXT,
            source_url TEXT,
            published_at TEXT,
            discovered_at TEXT,
            status TEXT DEFAULT 'Needs review'
        )
        """
    )
    existing = {
        row[1] for row in db.execute("PRAGMA table_info(buyer_discovery_leads)").fetchall()
    }
    additions = {
        "crop_name": "TEXT",
        "title": "TEXT",
        "summary": "TEXT",
        "source_name": "TEXT",
        "source_url": "TEXT",
        "published_at": "TEXT",
        "discovered_at": "TEXT",
        "status": "TEXT DEFAULT 'Needs review'",
    }
    for column, definition in additions.items():
        if column not in existing:
            db.execute(f"ALTER TABLE buyer_discovery_leads ADD COLUMN {column} {definition}")
    db.commit()


def _enriched_summary(article: dict, classification: dict) -> str:
    evidence = classification["active_evidence"] or classification["buyer_evidence"]
    evidence_text = ", ".join(evidence[:8]) if evidence else "No direct buyer/procurement wording identified"
    original = article.get("summary") or "No article summary supplied by the publisher."
    return (
        f"Discovery category: Global public-source search\n"
        f"Classification: {classification['classification']}\n"
        f"Relevance score: {classification['score']}/20\n"
        f"Evidence found: {evidence_text}\n"
        f"Verification: UNVERIFIED PUBLIC ARTICLE — this is a research lead, not a confirmed buyer or live order. "
        f"Open the original source and independently verify the organisation, contact details, product, "
        f"quantity, delivery destination and procurement closing date.\n"
        f"Original summary: {original}"
    )


def discover_buyer_leads(db, crops=None) -> dict:
    """
    Search international public trade signals and save articles for human review.

    Compatible with the Flask route:
        discover_buyer_leads(db, crops=selected_crops)

    This function deliberately does not add anything to the buyers table.
    """
    _ensure_table(db)
    selected = list(dict.fromkeys(crops or CROPS))
    selected = [crop for crop in selected if crop in CROPS]
    if not selected:
        selected = CROPS[:]

    new_leads = 0
    duplicates_skipped = 0
    errors = []
    scanned = 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(_fetch_crop_feed, crop) for crop in selected]
        results = [future.result() for future in concurrent.futures.as_completed(futures)]

    # Stable ordering makes database attribution deterministic when the same URL
    # appears in multiple crop feeds.
    results.sort(key=lambda result: selected.index(result[0]))

    for crop_name, articles, error in results:
        if error:
            errors.append(error)
            continue

        for article in articles:
            scanned += 1
            source_url = article["source_url"]

            # A source URL is stored once. Existing review status is never changed.
            existing = db.execute(
                "SELECT id FROM buyer_discovery_leads WHERE source_url = ? LIMIT 1",
                (source_url,),
            ).fetchone()
            if existing:
                duplicates_skipped += 1
                continue

            classification = _classify_lead(
               article["title"],
               article["summary"],
               crop_name=crop_name,
               published_at=article.get("published_at"),
             )
            summary = _enriched_summary(article, classification)
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")

            db.execute(
                """
                INSERT INTO buyer_discovery_leads
                    (crop_name, title, summary, source_name, source_url,
                     published_at, discovered_at, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    crop_name,
                    article["title"],
                    summary,
                    article["source_name"],
                    source_url,
                    article["published_at"],
                    now,
                    "Needs review",
                ),
            )
            new_leads += 1

    db.commit()
    return {
        "new_leads": new_leads,
        "duplicates_skipped": duplicates_skipped,
        "errors": errors,
        "scanned": scanned,
        "crops_searched": len(selected),
        "sources_checked": len(selected),
    }


def get_buyer_discovery_leads(db, crop_name=None, limit=100):
    """Return newest leads, prioritising stronger signals while retaining all labels."""
    _ensure_table(db)
    try:
        limit = max(1, min(int(limit), 500))
    except (TypeError, ValueError):
        limit = 100

    priority = """
        CASE
            WHEN summary LIKE '%Classification: Active procurement signal%' THEN 1
            WHEN summary LIKE '%Classification: Potential buyer organisation%' THEN 2
            WHEN summary LIKE '%Classification: Market intelligence%' THEN 3
            WHEN summary LIKE '%Classification: Low relevance%' THEN 4
            ELSE 5
        END
    """

    if crop_name and crop_name != "All":
        return db.execute(
            f"""
            SELECT * FROM buyer_discovery_leads
            WHERE crop_name = ?
            ORDER BY {priority}, discovered_at DESC, id DESC
            LIMIT ?
            """,
            (crop_name, limit),
        ).fetchall()

    return db.execute(
        f"""
        SELECT * FROM buyer_discovery_leads
        ORDER BY {priority}, discovered_at DESC, id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


def update_discovery_lead_status(db, lead_id, status):
    """Update a human review label without changing the discovery evidence."""
    allowed = {"Needs review", "Potential buyer", "Not relevant"}
    if status not in allowed:
        raise ValueError("Invalid discovery lead status.")
    _ensure_table(db)
    db.execute(
        "UPDATE buyer_discovery_leads SET status = ? WHERE id = ?",
        (status, int(lead_id)),
    )
    db.commit()
