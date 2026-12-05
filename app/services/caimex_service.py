"""CAIMEx: Central agricultural intelligence service for SmartAgri."""

import os
import re
from pathlib import Path

import requests


CAIMEX_API_URL = "https://api.caimex.ai/v1/chat/completions"
CAIMEX_MODEL = "caimex/auto"


def load_api_key():
    """Load the CAIMEx API key without exposing it."""
    key = os.environ.get("CAIMEX_API_KEY")

    if key:
        return key.strip()

    env_path = Path(__file__).resolve().parents[2] / ".env"

    if env_path.exists():
        for line in env_path.read_text(
            encoding="utf-8"
        ).splitlines():

            if line.strip().startswith("CAIMEX_API_KEY="):
                return line.split("=", 1)[1].strip().strip(
                    "\"'"
                )

    return None


def _rows(db, query, params=()):
    """Return database rows as ordinary dictionaries."""
    return [
        dict(row)
        for row in db.execute(query, params).fetchall()
    ]


def _contains(question, words):
    question = question.lower()
    return any(word in question for word in words)


def _extract_crop(question, db):
    """Identify a crop mentioned in the question."""
    crops = _rows(
        db,
        "SELECT crop_name FROM crops ORDER BY crop_name"
    )

    question_lower = question.lower()

    for crop in crops:
        name = crop["crop_name"]

        if name.lower() in question_lower:
            return name

    return None


def _extract_hectares(question):
    """Extract a clearly stated land area."""
    patterns = [
        r"(\d+(?:\.\d+)?)\s*hectares?",
        r"(\d+(?:\.\d+)?)\s*ha\b",
    ]

    for pattern in patterns:
        match = re.search(pattern, question.lower())

        if match:
            return float(match.group(1))

    return None


def _add_section(context, title, data):
    if data:
        context.append(f"\n### {title}\n{data}")


def get_smartagri_context(db, question):
    """
    Retrieve relevant information across SmartAgri.

    Personal contact information is deliberately excluded.
    """

    question_lower = question.lower()
    context = []

    crop_name = _extract_crop(question, db)
    hectares = _extract_hectares(question)

    # --------------------------------------------------
    # 1. CROP KNOWLEDGE AND CROP EXPLORER
    # --------------------------------------------------

    if _contains(question, [
        "crop", "crops", "maize", "sorghum", "millet",
        "cowpea", "groundnut", "soybean", "sunflower",
        "bambara", "farming", "plant"
    ]):

        if crop_name:
            crops = _rows(
                db,
                "SELECT * FROM crops WHERE LOWER(crop_name)=LOWER(?)",
                (crop_name,)
            )
        else:
            crops = _rows(
                db,
                "SELECT * FROM crops ORDER BY crop_name LIMIT 20"
            )

        _add_section(context, "Crop Explorer and Crop Knowledge", crops)

    # --------------------------------------------------
    # 2. CROP ADVISOR
    # --------------------------------------------------

    if _contains(question, [
        "suitable", "suitability", "recommend",
        "recommendation", "natural region",
        "region", "soil", "rainfed", "irrigation",
        "water requirement"
    ]):

        if crop_name:
            advisor_data = _rows(
                db,
                """
                SELECT crop_name, suitable_regions,
                       water_requirement, suitable_soils,
                       soil_notes, description,
                       information_source
                FROM crops
                WHERE LOWER(crop_name)=LOWER(?)
                """,
                (crop_name,)
            )
        else:
            advisor_data = _rows(
                db,
                """
                SELECT crop_name, suitable_regions,
                       water_requirement, suitable_soils,
                       soil_notes, information_source
                FROM crops
                WHERE advisor_enabled=1
                ORDER BY crop_name
                """
            )

        _add_section(
            context,
            "Crop Advisor: Recorded Suitability Information",
            advisor_data
        )

    # --------------------------------------------------
    # 3. CROP INPUT REQUIREMENTS
    # --------------------------------------------------

    if _contains(question, [
        "input", "seed", "fertiliser", "fertilizer",
        "chemical", "compound", "basal", "top dressing",
        "requirements", "production cost", "cost of production"
    ]):

        if crop_name:
            input_data = _rows(
                db,
                """
                SELECT crop_name, input_name,
                       quantity_per_hectare, unit,
                       unit_price, price_source,
                       price_date, verified,
                       agronomic_source, notes
                FROM crop_inputs
                WHERE LOWER(crop_name)=LOWER(?)
                """,
                (crop_name,)
            )
        else:
            input_data = _rows(
                db,
                """
                SELECT crop_name, input_name,
                       quantity_per_hectare, unit,
                       unit_price, price_source,
                       price_date, verified,
                       agronomic_source, notes
                FROM crop_inputs
                ORDER BY crop_name
                LIMIT 60
                """
            )

        _add_section(
            context,
            "Crop Input Requirements",
            input_data
        )

     # --------------------------------------------------
    # 4. CROP BUDGET AND SUPPLIER PRICES
    # --------------------------------------------------

    if _contains(question, [
        "budget", "farm budget", "input cost",
        "input price", "input prices",
        "supplier price", "supplier prices",
        "verified price", "verified prices",
        "price information", "fertiliser price",
        "fertilizer price", "seed price",
        "how much will it cost", "cost estimate"
    ]):

        if crop_name and hectares:
            try:
                from app.services.crop_budget import (
                    calculate_crop_budget
                )

                budget = calculate_crop_budget(
                    db,
                    crop_name,
                    hectares
                )

                _add_section(
                    context,
                    "Calculated Crop Budget",
                    budget
                )

            except Exception as error:
                context.append(
                    "\nCrop budget calculation could not be completed: "
                    + str(error)
                )

        elif crop_name:
            context.append(
                "\nA crop was identified, but the farmer's land "
                "size was not provided. Ask for the number of "
                "hectares before calculating a budget."
            )

        if crop_name:
            input_names = _rows(
                db,
                """
                SELECT DISTINCT input_name
                FROM crop_inputs
                WHERE LOWER(crop_name)=LOWER(?)
                """,
                (crop_name,)
            )
        else:
            input_names = _rows(
                db,
                "SELECT DISTINCT input_name FROM crop_inputs LIMIT 30"
            )

        try:
            from app.services.supplier_price_service import (
                get_average_supplier_prices
            )

            supplier_data = []

            for item in input_names:
                input_name = item["input_name"]

                prices = get_average_supplier_prices(
                    db,
                    input_name,
                    currency="USD"
                )

                if prices:
                    supplier_data.append({
                        "crop": crop_name or "Not specified",
                        "input": input_name,
                        "quotation_status": (
                            "VERIFIED SUPPLIER QUOTATION AVAILABLE"
                        ),
                        "supplier_prices": prices
                    })

            _add_section(
                context,
                "Verified Supplier Price Information",
                supplier_data
            )

            if supplier_data:
                context.append(
                    "\nIMPORTANT PRICE INTERPRETATION: The verified "
                    "supplier quotations above are separate from the "
                    "unit_price field in the crop_inputs table. A "
                    "unit_price of zero or an unverified value in "
                    "crop_inputs does NOT mean that no supplier "
                    "quotation exists. When a verified supplier "
                    "quotation matches a crop input, report that "
                    "quotation, its package size, price, supplier, "
                    "source and date. Clearly distinguish the "
                    "supplier quotation from the crop's default "
                    "input-price field. Do not claim that no verified "
                    "price exists when a matching verified quotation "
                    "is provided above."
                )
            else:
                context.append(
                    "\nNo matching verified supplier quotations "
                    "were returned by the supplier-price service "
                    "for the requested input names and currency. "
                    "Do not invent prices."
                )

        except Exception as error:
            context.append(
                "\nSupplier price retrieval was unavailable: "
                + str(error)
            )

    # --------------------------------------------------
    # 5. INVESTMENT CALCULATOR
    # --------------------------------------------------

    if _contains(question, [
        "investment", "return on investment", "roi",
        "profitability", "break even", "break-even",
        "expected profit", "expected revenue",
        "financial return"
    ]):

        context.append(
            "\nInvestment Calculator: SmartAgri can calculate "
            "total investment, expected harvest, revenue, "
            "profit or loss, break-even selling price and ROI. "
            "A reliable calculation requires land size, input "
            "and operating costs, expected yield per hectare, "
            "and selling price per tonne. Do not invent missing values."
        )

    # --------------------------------------------------
    # 6. MARKET INTELLIGENCE
    # --------------------------------------------------

    if _contains(question, [
        "market", "price", "demand", "supply",
        "market opportunity", "market trend",
        "selling price", "market intelligence"
    ]):

        if crop_name:
            market_data = _rows(
                db,
                """
                SELECT crop_name, market, demand_level,
                       supply_level, price, currency,
                       opportunity, risk, source, report_date
                FROM market_reports
                WHERE LOWER(crop_name)=LOWER(?)
                ORDER BY report_date DESC
                LIMIT 15
                """,
                (crop_name,)
            )
        else:
            market_data = _rows(
                db,
                """
                SELECT crop_name, market, demand_level,
                       supply_level, price, currency,
                       opportunity, risk, source, report_date
                FROM market_reports
                ORDER BY report_date DESC
                LIMIT 20
                """
            )

        _add_section(
            context,
            "Market Intelligence Reports",
            market_data
        )

        context.append(
            "\nMarket reports are recorded information, not "
            "automatically verified live market quotations. "
            "Always identify their source and report date."
        )

    # --------------------------------------------------
    # 7. BUYER MATCHING
    # --------------------------------------------------

    if _contains(question, [
        "buyer", "buyers", "exporter", "importer",
        "who can buy", "find a buyer",
        "sell my produce", "potential customer"
    ]):

        if crop_name:
            buyer_data = _rows(
                db,
                """
                SELECT buyer_name, country, crop_required,
                       quantity_required, unit, source,
                       verified, source_url, last_checked
                FROM buyers
                WHERE LOWER(crop_required)=LOWER(?)
                ORDER BY verified DESC
                LIMIT 20
                """,
                (crop_name,)
            )
        else:
            buyer_data = _rows(
                db,
                """
                SELECT buyer_name, country, crop_required,
                       quantity_required, unit, source,
                       verified, source_url, last_checked
                FROM buyers
                ORDER BY verified DESC
                LIMIT 20
                """
            )

        _add_section(
            context,
            "Buyer Matching Records",
            buyer_data
        )

        context.append(
            "\nA buyer record is not proof of a current purchase "
            "request. Only records explicitly marked verified "
            "are classified as verified in SmartAgri."
        )

    # --------------------------------------------------
    # 8. AUTOMATIC BUYER DISCOVERY
    # --------------------------------------------------

    if _contains(question, [
        "discover", "discovery", "international buyer",
        "global buyer", "buyer leads", "procurement",
        "import demand", "foreign buyer"
    ]):

        if crop_name:
            leads = _rows(
                db,
                """
                SELECT crop_name, title, summary,
                       source_name, source_url,
                       published_at, discovered_at, status
                FROM buyer_discovery_leads
                WHERE LOWER(crop_name)=LOWER(?)
                ORDER BY discovered_at DESC
                LIMIT 20
                """,
                (crop_name,)
            )
        else:
            leads = _rows(
                db,
                """
                SELECT crop_name, title, summary,
                       source_name, source_url,
                       published_at, discovered_at, status
                FROM buyer_discovery_leads
                ORDER BY discovered_at DESC
                LIMIT 20
                """
            )

        _add_section(
            context,
            "Automatically Discovered Buyer Leads",
            leads
        )

        context.append(
            "\nAutomatically discovered public search results "
            "are potential leads, not confirmed buyers or "
            "confirmed procurement opportunities."
        )

    # --------------------------------------------------
    # 9. PRODUCE MARKETPLACE
    # --------------------------------------------------

    if _contains(question, [
        "marketplace", "produce listing", "available produce",
        "farmer selling", "available stock", "harvest for sale"
    ]):

        if crop_name:
            listings = _rows(
                db,
                """
                SELECT p.crop_name, p.quantity_available,
                       p.unit, p.expected_price, p.currency,
                       p.availability_date, p.quality_grade,
                       p.status, p.created_at, f.location
                FROM produce_listings p
                JOIN farmers f ON f.id=p.farmer_id
                WHERE LOWER(p.crop_name)=LOWER(?)
                  AND p.status='Available'
                ORDER BY p.created_at DESC
                LIMIT 20
                """,
                (crop_name,)
            )
        else:
            listings = _rows(
                db,
                """
                SELECT p.crop_name, p.quantity_available,
                       p.unit, p.expected_price, p.currency,
                       p.availability_date, p.quality_grade,
                       p.status, p.created_at, f.location
                FROM produce_listings p
                JOIN farmers f ON f.id=p.farmer_id
                WHERE p.status='Available'
                ORDER BY p.created_at DESC
                LIMIT 20
                """
            )

        _add_section(
            context,
            "SmartAgri Produce Marketplace",
            listings
        )

        context.append(
            "\nMarketplace listings show produce recorded as "
            "available. Confirm availability and quality with "
            "the seller before making a transaction."
        )

    # --------------------------------------------------
    # 10. EXPORT READINESS
    # --------------------------------------------------

    if _contains(question, [
        "export", "exporting", "export readiness",
        "international trade", "certification",
        "export requirements", "export documentation"
    ]):

        if crop_name:
            export_data = _rows(
                db,
                """
                SELECT crop_name, production_quantity,
                       quality_confirmed, documentation_ready,
                       certification_ready, packaging_ready,
                       transport_ready, readiness_score,
                       created_at
                FROM export_assessments
                WHERE LOWER(crop_name)=LOWER(?)
                ORDER BY id DESC
                LIMIT 10
                """,
                (crop_name,)
            )
        else:
            export_data = _rows(
                db,
                """
                SELECT crop_name, production_quantity,
                       quality_confirmed, documentation_ready,
                       certification_ready, packaging_ready,
                       transport_ready, readiness_score,
                       created_at
                FROM export_assessments
                ORDER BY id DESC
                LIMIT 15
                """
            )

        _add_section(
            context,
            "Export Readiness Assessments",
            export_data
        )

        context.append(
            "\nExport readiness scores are preliminary planning "
            "indicators. They do not guarantee compliance with "
            "the laws, certification rules or import requirements "
            "of a destination country."
        )

    # --------------------------------------------------
    # 11. CROP HEALTH AND OUTBREAK WATCH
    # --------------------------------------------------

    if _contains(question, [
        "crop health", "disease", "pest", "symptom",
        "symptoms", "outbreak", "yellow leaves",
        "brown spots", "wilting", "plant health"
    ]):

        if crop_name:
            health_data = _rows(
                db,
                """
                SELECT crop_name, location, symptoms,
                       severity, guidance, status, created_at
                FROM crop_health_reports
                WHERE LOWER(crop_name)=LOWER(?)
                ORDER BY created_at DESC
                LIMIT 20
                """,
                (crop_name,)
            )
        else:
            health_data = _rows(
                db,
                """
                SELECT crop_name, location, symptoms,
                       severity, guidance, status, created_at
                FROM crop_health_reports
                ORDER BY created_at DESC
                LIMIT 20
                """
            )

        _add_section(
            context,
            "Crop Health Reports",
            health_data
        )

        try:
            from app.services.crop__health import (
                detect_crop_outbreaks
            )

            outbreaks = detect_crop_outbreaks(
                db,
                minimum_farmers=3,
                days=14
            )

            _add_section(
                context,
                "SmartAgri Early Warning and Outbreak Detection",
                outbreaks
            )

        except Exception as error:
            context.append(
                "\nOutbreak detection was unavailable: "
                + str(error)
            )

        context.append(
            "\nCrop health reports and outbreak alerts are "
            "indicators for investigation. They do not confirm "
            "a disease diagnosis. Farmers should consult an "
            "agricultural extension officer."
        )

    # --------------------------------------------------
    # 12. WEATHER
    # --------------------------------------------------

    if _contains(question, [
        "weather", "forecast", "rainfall",
        "temperature", "humidity", "wind",
        "rain tomorrow", "weather conditions"
    ]):

        locations = re.findall(
            r"\b(?:in|for|at)\s+([A-Za-z][A-Za-z\s-]{1,35})",
            question,
            flags=re.IGNORECASE
        )

        location = None

        if locations:
            location = locations[-1].strip(" ?.,")

        if location:
            try:
                from app.services.weather_service import get_weather

                weather = get_weather(location)

                _add_section(
                    context,
                    f"Weather Information for {location}",
                    weather
                )

            except Exception as error:
                context.append(
                    "\nLive weather retrieval was unsuccessful: "
                    + str(error)
                )
        else:
            context.append(
                "\nThe user has not specified a weather location. "
                "Ask which town or farming area they want a forecast for."
            )

        historical_weather = _rows(
            db,
            """
            SELECT location, temperature, rainfall,
                   humidity, wind_speed, weather_condition,
                   source, recorded_at
            FROM weather_records
            ORDER BY recorded_at DESC
            LIMIT 10
            """
        )

        _add_section(
            context,
            "Previously Recorded Weather Information",
            historical_weather
        )

    # --------------------------------------------------
    # 13. GENERAL SMARTAGRI MODULE DIRECTORY
    # --------------------------------------------------

    if not context:
        module_summary = [
            "Crop Explorer and crop knowledge",
            "Crop Advisor and suitability assessment",
            "Crop input requirements",
            "Crop Budget Planner and supplier prices",
            "Investment Calculator",
            "Weather and forecasts",
            "Market Intelligence",
            "Buyer Matching",
            "Automatic Buyer Discovery",
            "Produce Marketplace",
            "Export Readiness",
            "Crop Health and Outbreak Detection",
        ]

        context.append(
            "\nSmartAgri provides the following modules:\n"
            + "\n".join(f"- {item}" for item in module_summary)
        )

        context.append(
            "\nAsk the user what crop, farming activity, "
            "market or agricultural decision they need help with."
        )

    return "\n".join(
        str(section) for section in context
    )

def get_caimex_response(db, question):
    """Generate concise, practical, farmer-friendly CAIMEx answers."""

    question = (question or "").strip()

    if not question:
        return {
            "response": "Please enter an agricultural question.",
            "source": "SmartAgri"
        }

    api_key = load_api_key()

    if not api_key:
        return {
            "response": (
                "CAIMEx API key was not found. "
                "Check your .env configuration."
            ),
            "source": "Configuration"
        }

    try:
        smartagri_context = get_smartagri_context(db, question)

        system_prompt = """
You are CAIMEx, SmartAgri's agricultural intelligence assistant.

Your purpose is to help farmers make better agricultural
decisions using information available through SmartAgri.

IMPORTANT RESPONSE RULES:

1. Use simple, everyday English that an ordinary farmer
   can understand.
2. Keep answers between 100 and 150 words whenever possible.
3. For simple questions, answer in 50 words or fewer.
4. Give the direct answer first.
5. Avoid lengthy introductions and unnecessary background.
6. Avoid complicated scientific terminology. Explain a
   technical term briefly if it is necessary.
7. Do not repeat the same information.
8. Use short paragraphs and simple bullet points.
9. Give no more than three practical recommendations
   unless the farmer specifically requests more.
10. Do not use large tables unless the farmer requests them.

PREFERRED ANSWER STRUCTURE:

**Answer:** Give the main conclusion.

**What this means:** Explain the important information
in simple language.

**What to do:** Give up to three practical actions.

**Important warning:** Include only when a significant
risk or uncertainty needs to be highlighted.

AGRICULTURAL ACCURACY:

- Use the SmartAgri information supplied with the question.
- Never invent crop prices, supplier quotations, buyers,
  contact details, weather observations or yields.
- Clearly distinguish verified information from estimates,
  demonstrations and unverified information.
- Ask for missing information when a calculation requires it.
- Do not present partial budgets as complete farm costs.
- Distinguish supplier quotation verification from
  agronomic input verification.
- Never claim that a buyer is actively purchasing unless
  the supplied evidence establishes that.
- Treat discovered buyer leads as potential leads,
  not confirmed procurement opportunities.
- Treat seasonal forecasts as estimates, not guarantees.
- Treat crop disease alerts as warnings, not confirmed
  diagnoses.
- Explain important limitations without overwhelming
  the farmer with technical details.

FINANCIAL CALCULATIONS:

When SmartAgri provides a calculated budget, use its
actual figures.

If some input prices are missing:
- State which costs have verified prices.
- Identify missing prices.
- Clearly label the total as partial.
- Never invent the missing amounts.

For profitability calculations, explain the assumptions
and identify any missing figures.

SMARTAGRI MODULES:

You can assist with:
- Crop selection and suitability.
- Crop input requirements.
- Farm budgets and supplier prices.
- Investment and profitability.
- Weather and seasonal outlooks.
- Crop health and outbreak warnings.
- Market intelligence.
- Finding potential buyers.
- Produce marketplace listings.
- Export readiness.

YOUR TONE:

Be practical, clear, professional and helpful.

Speak like an experienced agricultural adviser
explaining something to a farmer.

Do not sound like an academic textbook.

Your objective is not to give the longest answer.
Your objective is to help the farmer understand
what is happening and what to do next.

The SmartAgri information below is the available
evidence for answering the farmer's question.
It may be incomplete. Never invent missing information.
"""

        messages = [
            {
                "role": "system",
                "content": system_prompt
            },
            {
                "role": "system",
                "content": (
                    "RELEVANT INFORMATION RETRIEVED FROM SMARTAGRI:\n\n"
                    + smartagri_context[:14000]
                )
            },
            {
                "role": "user",
                "content": question
            }
        ]

        response = requests.post(
            CAIMEX_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            },
            json={
                "model": CAIMEX_MODEL,
                "messages": messages,
                "temperature": 0.3,
                "max_tokens": 450
            },
            timeout=90
        )

        response.raise_for_status()

        result = response.json()

        answer = result["choices"][0]["message"]["content"]

        if not answer or not answer.strip():
            raise ValueError("CAIMEx returned an empty answer.")

        return {
            "response": answer.strip(),
            "source": "CAIMEx + SmartAgri Knowledge"
        }

    except requests.exceptions.Timeout:
        return {
            "response": (
                "CAIMEx took too long to respond. "
                "Please try again."
            ),
            "source": "CAIMEx connection"
        }

    except requests.exceptions.RequestException:
        return {
            "response": (
                "CAIMEx could not connect to its AI service. "
                "Please check your internet connection."
            ),
            "source": "CAIMEx connection"
        }

    except (KeyError, IndexError, TypeError, ValueError):
        return {
            "response": (
                "CAIMEx received an unexpected response. "
                "Please try again."
            ),
            "source": "CAIMEx response"
        }

    except Exception:
        return {
            "response": (
                "CAIMEx encountered an internal error. "
                "Please try again."
            ),
            "source": "SmartAgri"
        }
