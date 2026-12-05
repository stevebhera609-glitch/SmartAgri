"""SmartAgri public-source buyer discovery.

Discovers agricultural procurement signals, potential buyers and
market intelligence from public news/RSS sources.

Search results are unverified leads, NOT confirmed purchase orders.
"""

from datetime import datetime, timezone, timedelta
from urllib.parse import quote_plus
from email.utils import parsedate_to_datetime
import html
import re
import xml.etree.ElementTree as ET

import requests


# ============================================================
# 1. SUPPORTED CROPS
# ============================================================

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


# ============================================================
# 2. PUBLIC SEARCH QUERIES
# ============================================================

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


# ============================================================
# 3. CLASSIFICATION EVIDENCE
# ============================================================

ACTIVE_PROCUREMENT_TERMS = [
    "seeking suppliers",
    "looking for suppliers",
    "request for quotation",
    "request for proposals",
    "invitation to bid",
    "invitation for bids",
    "procurement notice",
    "open tender",
    "tender for supply",
    "wants to buy",
    "looking to buy",
    "plans to purchase",
    "buying maize from farmers",
    "buying grain from farmers",
    "invites bids",
    "call for tenders",
]


BUYER_TERMS = [
    "grain miller",
    "grain millers",
    "milling company",
    "food processor",
    "food processing company",
    "feed manufacturer",
    "animal feed manufacturer",
    "grain importer",
    "maize importer",
    "commodity trader",
    "grain trader",
    "agricultural wholesaler",
    "grain wholesaler",
    "food manufacturer",
    "agricultural buyer",
    "grain buyer",
]


GENERAL_NEWS_TERMS = [

    # Production and supply
    "forecast",
    "outlook",
    "production forecast",
    "harvest forecast",
    "production increases",
    "production declines",
    "crop production",
    "harvest season",
    "surplus",
    "shortage",
    "supply increases",
    "supply declines",

    # Market prices
    "prices rise",
    "prices fall",
    "price increase",
    "price decreases",
    "buying price",
    "buying prices",
    "market prices",
    "market tighten",
    "market outlook",
    "market analysis",

    # Purchasing and demand activity
    "back buying",
    "buying maize",
    "buying grain",
    "maize demand",
    "grain demand",
    "import demand",
    "export demand",
    "demand increases",
    "demand declines",
    "buyers return",
    "countries buying",
    "purchase of maize",
    "maize purchases",
    "grain purchases",

    # Trade and international markets
    "export ban",
    "import statistics",
    "food imports",
    "maize imports",
    "grain imports",
    "maize exports",
    "grain exports",
    "international trade",
    "commodity trade",

    # General agricultural information
    "weather",
    "drought",
    "farmers struggle",
    "farmers grapple",
    "food security",

    # Completed procurement announcements
    "awards food supply contracts",
    "awarded food supply contracts",
    "contracts awarded",
    "contract awarded",
    "signs supply contract",
    "signed supply contract",
    "completed procurement",
]


REGION_TERMS = [
    "zimbabwe",
    "zambia",
    "south africa",
    "botswana",
    "mozambique",
    "malawi",
    "namibia",
    "africa",
]


# ============================================================
# 4. DATABASE SETUP
# ============================================================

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


# ============================================================
# 5. RSS TEXT PROCESSING
# ============================================================

def _text(element, tag):

    node = element.find(tag)

    if node is None:
        return ""

    return (node.text or "").strip()


def _clean_html(value):

    value = html.unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)

    return re.sub(r"\s+", " ", value).strip()


# ============================================================
# 6. BUYER LEAD CLASSIFICATION
# ============================================================

def _classify_lead(title, summary, category):
    """
    Classify public articles using textual evidence.

    A search category alone does not prove that an organisation
    is a buyer or that it is currently purchasing produce.

    Completed contract announcements are not active procurement.
    """

    title_text = (title or "").lower()
    summary_text = (summary or "").lower()

    text = f"{title_text} {summary_text}"

    # --------------------------------------------------------
    # A. Detect completed procurement announcements
    # --------------------------------------------------------

    completed_procurement_terms = [
        "awards food supply contracts",
        "awarded food supply contracts",
        "contracts awarded",
        "contract awarded",
        "signed supply contract",
        "signs supply contract",
        "completed procurement",
    ]

    completed_matches = [
        term for term in completed_procurement_terms
        if term in text
    ]

    # --------------------------------------------------------
    # B. Detect active procurement evidence
    # --------------------------------------------------------

    procurement_matches = [
        term for term in ACTIVE_PROCUREMENT_TERMS
        if term in text
    ]

    # Detect supplier-seeking phrases containing crop names.

    supplier_patterns = [
        (
            "seeking suppliers",
            r"\bseeking\s+(?:[\w-]+\s+){1,3}suppliers\b"
        ),
        (
            "looking for suppliers",
            r"\blooking\s+for\s+(?:[\w-]+\s+){1,3}suppliers\b"
        ),
    ]

    for evidence, pattern in supplier_patterns:

        if (
            re.search(pattern, text)
            and evidence not in procurement_matches
        ):
            procurement_matches.append(evidence)

    # Completed contracts must not be presented as active buying.

    if completed_matches:

        procurement_matches = []

    # --------------------------------------------------------
    # C. Detect potential buyer organisations
    # --------------------------------------------------------

    buyer_matches = [
        term for term in BUYER_TERMS
        if term in text
    ]

    # --------------------------------------------------------
    # D. Detect general market intelligence
    # --------------------------------------------------------

    general_matches = [
        term for term in GENERAL_NEWS_TERMS
        if term in text
    ]

    region_matches = [
        term for term in REGION_TERMS
        if term in text
    ]

    # --------------------------------------------------------
    # E. Classification and scoring
    # --------------------------------------------------------

    if completed_matches:

        classification = "Market intelligence"

        score = 2

    elif procurement_matches:

        classification = "Active procurement signal"

        score = (
            12 + min(len(procurement_matches) * 2, 5)
        )

    elif buyer_matches:

        classification = "Potential buyer organisation"

        score = (
            7 + min(len(buyer_matches) * 2, 5)
        )

    elif general_matches:

        classification = "Market intelligence"

        score = 2

    else:

        classification = "Low relevance"

        score = 0

    # Regional relevance bonus.

    score += min(len(region_matches), 2)

    # General news weakens the strength of a potential buyer signal.

    if (
        general_matches
        and classification == "Potential buyer organisation"
    ):
        score -= 2

    # Search category is supporting context, not proof.

    if (
        category == "Procurement Notice"
        and procurement_matches
    ):
        score += 1

    score = max(0, min(score, 20))

    return {
        "classification": classification,
        "relevance_score": score,
        "procurement_evidence": procurement_matches,
        "buyer_evidence": buyer_matches,
    }


# ============================================================
# 7. PUBLICATION FRESHNESS
# ============================================================

def _freshness(published_at):

    if not published_at:
        return "Publication date unknown"

    try:

        published = parsedate_to_datetime(published_at)

        if published.tzinfo is None:
            published = published.replace(
                tzinfo=timezone.utc
            )

        age = datetime.now(timezone.utc) - published

        if age < timedelta(days=0):
            return "Publication date in future"

        if age <= timedelta(days=30):
            return "Recent"

        if age <= timedelta(days=180):
            return "Older"

        return "Outdated"

    except (
        TypeError,
        ValueError,
        OverflowError
    ):

        return "Publication date unknown"


# ============================================================
# 8. BUYER DISCOVERY ENGINE
# ============================================================

def discover_buyer_leads(
    db,
    crops=None,
    max_per_query=10,
    timeout=15
):
    """
    Search public RSS sources and save classified agricultural leads.

    Existing records are updated without changing their review status.
    """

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
    updated = 0
    checked = 0

    errors = []
    category_counts = {}

    now = datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    )

    try:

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

                        root = ET.fromstring(
                            response.content
                        )

                        items = root.findall(".//item")

                        for item in items[:max_per_query]:

                            title = _text(item, "title")

                            link = _text(item, "link")

                            summary = _clean_html(
                                _text(item, "description")
                            )

                            published = _text(
                                item,
                                "pubDate"
                            )

                            source_name = _text(
                                item,
                                "source"
                            )

                            if not title or not link:
                                continue

                            checked += 1

                            # Classify article.

                            analysis = _classify_lead(
                                title,
                                summary,
                                category
                            )

                            freshness = _freshness(
                                published
                            )

                            # Store evidence for human review.

                            enriched_summary = (
                                f"Discovery category: {category}. "

                                f"Classification: "
                                f"{analysis['classification']}. "

                                f"Relevance score: "
                                f"{analysis['relevance_score']}/20. "

                                f"Freshness: {freshness}. "

                                f"Procurement evidence: "
                                f"{', '.join(analysis['procurement_evidence']) or 'None found'}. "

                                f"Buyer evidence: "
                                f"{', '.join(analysis['buyer_evidence']) or 'None found'}. "

                                "Verification: Unverified public-source lead. "

                                f"Original summary: {summary}"
                            )

                            # Check whether this lead already exists.

                            existing = db.execute("""
                                SELECT id
                                FROM buyer_discovery_leads
                                WHERE source_url = ?
                            """, (
                                link,
                            )).fetchone()

                            # Insert or update the lead.

                            db.execute("""
                                INSERT INTO buyer_discovery_leads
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

                                VALUES (
                                    ?, ?, ?, ?, ?, ?, ?,
                                    'Needs review'
                                )

                                ON CONFLICT(source_url) DO UPDATE SET

                                    crop_name = excluded.crop_name,
                                    title = excluded.title,
                                    summary = excluded.summary,
                                    source_name = excluded.source_name,
                                    published_at = excluded.published_at

                            """, (
                                crop,
                                title,
                                enriched_summary,
                                source_name,
                                link,
                                published,
                                now
                            ))

                            if existing:

                                updated += 1

                            else:

                                inserted += 1

                            category_counts[category] = (
                                category_counts.get(category, 0) + 1
                            )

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

    except Exception:

        db.rollback()

        raise

    finally:

        session.close()

    return {

        "crops_scanned": len(selected),

        "items_checked": checked,

        "new_leads": inserted,

        "updated_leads": updated,

        "duplicates_skipped": 0,

        "category_counts": category_counts,

        "errors": errors,

        "checked_at": now,
    }


# ============================================================
# 9. RETRIEVE DISCOVERED LEADS
# ============================================================

def get_buyer_discovery_leads(
    db,
    crop_name=None,
    limit=100
):

    _ensure_table(db)

    priority_order = """
        CASE
            WHEN summary LIKE '%Classification: Active procurement signal%'
                THEN 1

            WHEN summary LIKE '%Classification: Potential buyer organisation%'
                THEN 2

            WHEN summary LIKE '%Classification: Market intelligence%'
                THEN 3

            WHEN summary LIKE '%Classification: Low relevance%'
                THEN 4

            ELSE 5
        END
    """

    if crop_name:

        return db.execute(f"""
            SELECT *
            FROM buyer_discovery_leads
            WHERE crop_name = ?

            ORDER BY
                {priority_order} ASC,
                discovered_at DESC,
                id DESC

            LIMIT ?
        """, (
            crop_name,
            int(limit)
        )).fetchall()

    return db.execute(f"""
        SELECT *
        FROM buyer_discovery_leads

        ORDER BY
            {priority_order} ASC,
            discovered_at DESC,
            id DESC

        LIMIT ?
    """, (
        int(limit),
    )).fetchall()


# ============================================================
# 10. UPDATE LEAD REVIEW STATUS
# ============================================================

def update_discovery_lead_status(
    db,
    lead_id,
    status
):

    allowed = {
        "Needs review",
        "Potential buyer",
        "Not relevant"
    }

    if status not in allowed:

        raise ValueError(
            "Invalid discovery lead status."
        )

    _ensure_table(db)

    db.execute("""
        UPDATE buyer_discovery_leads
        SET status = ?
        WHERE id = ?
    """, (
        status,
        int(lead_id)
    ))

    db.commit()