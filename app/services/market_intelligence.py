from datetime import date
import math


VALID_LEVELS = ["Low", "Medium", "High"]


def add_market_report(
    db,
    crop_name,
    market,
    demand_level,
    supply_level,
    price,
    currency,
    opportunity,
    risk,
    source
):
    """Validate and save a market intelligence report."""

    crop_name = crop_name.strip()
    market = market.strip()
    currency = currency.strip().upper()
    source = source.strip()
    opportunity = opportunity.strip()
    risk = risk.strip()

    if not crop_name or not market:
        raise ValueError("Crop name and market are required.")

    if demand_level not in VALID_LEVELS:
        raise ValueError("Invalid demand level.")

    if supply_level not in VALID_LEVELS:
        raise ValueError("Invalid supply level.")

    if price is not None:

        price = float(price)

        if not math.isfinite(price) or price < 0:
            raise ValueError("Enter a valid non-negative price.")

    if not currency:
        raise ValueError("Currency is required.")

    if not source:
        raise ValueError("Please provide the information source.")

    if not opportunity:
        raise ValueError("Please describe the market opportunity.")

    if not risk:
        raise ValueError("Please describe the market risk.")

    report_date = date.today().isoformat()

    db.execute("""
        INSERT INTO market_reports (
            crop_name,
            market,
            demand_level,
            supply_level,
            price,
            currency,
            opportunity,
            risk,
            source,
            report_date
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        crop_name,
        market,
        demand_level,
        supply_level,
        price,
        currency,
        opportunity,
        risk,
        source,
        report_date
    ))

    db.commit()

    return True


def get_market_reports(db, crop_name=None):
    """Retrieve market reports, optionally filtered by crop."""

    if crop_name:

        reports = db.execute("""
            SELECT *
            FROM market_reports
            WHERE crop_name = ?
            ORDER BY report_date DESC, id DESC
        """, (crop_name,)).fetchall()

    else:

        reports = db.execute("""
            SELECT *
            FROM market_reports
            ORDER BY report_date DESC, id DESC
        """).fetchall()

    return reports


def analyse_market_report(report):
    """Analyse demand and supply to identify market conditions."""

    demand = report["demand_level"]
    supply = report["supply_level"]

    if demand == "High" and supply == "Low":

        status = "Potential High-Demand Opportunity"

        explanation = (
            "Demand is high while supply is low. "
            "This may indicate an opportunity for suppliers."
        )

    elif demand == "High" and supply == "High":

        status = "Competitive Market"

        explanation = (
            "Both demand and supply are high. "
            "Farmers should compare prices and production costs."
        )

    elif demand == "Low" and supply == "High":

        status = "Potential Oversupply Risk"

        explanation = (
            "Supply is high while demand is low. "
            "Farmers should investigate alternative markets."
        )

    elif demand == "Low" and supply == "Low":

        status = "Low Market Activity"

        explanation = (
            "Both demand and supply are low. "
            "Further market research is recommended."
        )

    else:

        status = "Moderate Market Conditions"

        explanation = (
            "Current demand and supply conditions "
            "require further market assessment."
        )

    return {
        "status": status,
        "explanation": explanation
    }


def get_market_dashboard(db):
    """Generate statistics for the market intelligence dashboard."""

    reports = get_market_reports(db)

    total_reports = len(reports)
    high_demand = 0
    high_opportunity = 0
    high_risk = 0

    for report in reports:

        if report["demand_level"] == "High":
            high_demand += 1

        analysis = analyse_market_report(report)

        if analysis["status"] == "Potential High-Demand Opportunity":
            high_opportunity += 1

        if analysis["status"] == "Potential Oversupply Risk":
            high_risk += 1

    return {
        "total_reports": total_reports,
        "high_demand": high_demand,
        "potential_opportunities": high_opportunity,
        "potential_risks": high_risk,
        "reports": reports
    }
