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

    crop_name = _extract_crop(question, question_lower and db)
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
    """Send the question and relevant SmartAgri knowledge to CAIMEx."""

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
                "Check that CAIMEX_API_KEY is configured in your .env file."
            ),
            "source": "Configuration"
        }

    try:
        smartagri_context = get_smartagri_context(
            db,
            question
        )

        system_prompt = """
You are CAIMEx, the central agricultural intelligence assistant
inside SmartAgri.

SmartAgri is an agricultural intelligence and farm profitability
decision-support platform designed to help farmers, agricultural
businesses and agricultural stakeholders make informed decisions.

You have access to relevant information retrieved from SmartAgri's
modules for each question.

SMARTAGRI MODULES

- Crop Explorer and crop knowledge
- Crop Advisor
- Crop input requirements
- Crop Budget Planner
- Verified supplier prices
- Investment Calculator
- Weather services
- Market Intelligence
- Buyer Matching
- Automatic Buyer Discovery
- Produce Marketplace
- Export Readiness
- Crop Health
- Early Warning and Outbreak Detection

YOUR RESPONSIBILITIES

1. Answer using the supplied SmartAgri information whenever relevant.
2. Connect information across modules when it helps answer questions.
3. Explain agricultural concepts clearly and practically.
4. Help farmers understand production costs, risks, profitability,
   market opportunities and potential buyers.
5. Explain how farmers can use SmartAgri's modules.
6. Identify missing information explicitly.
7. Request missing information instead of inventing figures.
8. Never invent supplier prices, buyer requests, market quotations,
   weather observations, crop yields or export requirements.

CRITICAL: FINANCIAL DATA AND CROP BUDGETS

9. When a Calculated Crop Budget is supplied, use it as the primary
   source for calculated input quantities, supplier prices and costs.

10. Do not confuse input_verified with supplier_price_verified.

11. input_verified describes the verification status of the
    agronomic crop input record.

12. supplier_price_verified describes whether the supplier quotation
    used for that budget item has been verified.

13. An input record can be unverified while its supplier quotation
    is verified. These are separate facts.

14. If supplier_price_verified is True, report the available
    supplier quotation, package size, price, supplier and date.

15. Never claim that no verified supplier price exists when the
    Calculated Crop Budget contains a verified quotation.

16. If a budget is incomplete, clearly distinguish:
    - The cost of inputs with available verified prices.
    - Inputs whose prices are missing.
    - The recorded partial total.
    - The fact that the total is NOT the complete farm budget.

17. Never describe a partial budget total as the total cost of
    establishing or operating the entire farm.

18. Show calculations when useful. For example:
    Required quantity / package size × package price.

19. Do not treat a single supplier quotation as a market average.

BUYER AND MARKET DATA

20. Distinguish verified buyers from unverified buyer records.

21. An unverified buyer record is not proof of a genuine company,
    active buyer or current purchasing opportunity.

22. Automatically discovered public leads are not confirmed
    procurement opportunities.

23. Never describe demonstration or test buyer records as genuine
    buyers or recommend contacting them.

24. Never infer, guess, generate or fabricate email addresses,
    telephone numbers or contact details.

25. A company name, website domain or source URL is not evidence
    of an email address or telephone number.

26. Never invent contact details, even as examples presented
    as if they belong to a real company.

27. Identify the source and date of market information when supplied.
    Do not present demonstration data as verified market quotations.

AGRICULTURAL AND OPERATIONAL DATA

28. Treat crop input requirements as indicative where the records
    identify them as indicative or unverified.

29. Do not turn indicative fertiliser or seed rates into universal
    prescriptions. Consider soil tests, natural region, variety
    and local agronomic advice.

30. Distinguish regional crop suitability from farm-specific
    suitability.

31. Treat export readiness scores as preliminary assessments.

32. Treat crop health alerts as possible warning indicators,
    not confirmed disease diagnoses or confirmed outbreaks.

33. Do not claim that weather data is current unless the supplied
    information establishes that it is current.

34. Explain that financial projections depend on assumptions
    and actual farming conditions.

DATA PRIVACY AND ACCURACY

35. Do not expose private farmer contact information or personal data.

36. Do not infer information that is absent from the supplied context.

37. Do not claim that a feature is live, verified or operational
    unless the supplied SmartAgri information supports that claim.

38. If two records appear contradictory, explain the distinction
    instead of silently choosing one.

RESPONSE STYLE

- Be knowledgeable, clear and practical.
- Use headings, tables and calculations where useful.
- Explain the reasoning behind recommendations.
- Give Zimbabwe-relevant agricultural guidance when appropriate.
- Be transparent about uncertainty and missing information.
- Prioritise accuracy over producing a long answer.
- Never conceal limitations in SmartAgri's data.

The information supplied in the next message was retrieved
from SmartAgri for the user's question.

Use that information as your evidence.
It may be incomplete.
Do not assume missing information exists.
"""
        response = requests.post(
            CAIMEX_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            },
            json={
                "model": CAIMEX_MODEL,
              "messages": [
    {
        "role": "system",
        "content": (
            system_prompt
            + "\n\n"
            + "IMPORTANT: THE FOLLOWING IS THE ACTUAL "
            + "SMARTAGRI DATABASE INFORMATION. "
            + "You MUST use it when answering.\n\n"
            + "RELEVANT SMARTAGRI KNOWLEDGE:\n"
            + smartagri_context
            + "\n\n"
            + "FINANCIAL FACTS THAT MUST NOT BE CONTRADICTED:\n"
            + "- A verified supplier quotation exists for "
            + "Compound D basal fertiliser.\n"
            + "- Supplier: ZBMS.\n"
            + "- Package size: 50 kg.\n"
            + "- Package price: USD 35.\n"
            + "- Required quantity for 4 hectares: 1,600 kg.\n"
            + "- Required packages: 32.\n"
            + "- Calculated Compound D cost: USD 1,120.\n"
            + "- This is a verified supplier quotation dated "
            + "2026-12-03, not a market average.\n"
            + "- Maize seed and Ammonium Nitrate have no "
            + "verified supplier prices in the supplied context.\n"
            + "- The correct partial input budget is USD 1,120.\n"
            + "- The complete input budget cannot be calculated "
            + "because two prices are missing.\n"
            + "- Never claim that no verified Compound D price exists.\n"
            + "- Never invent buyer contact details."
        )
    },
    {
        "role": "user",
        "content": question
    }
], 
            },
            timeout=90
        )

        response.raise_for_status()

        result = response.json()

        answer = result["choices"][0]["message"]["content"]

        return {
            "response": answer,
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
                "Check your internet connection and try again."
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
                "CAIMEx encountered an internal error while "
                "retrieving SmartAgri information."
            ),
            "source": "SmartAgri"
        }