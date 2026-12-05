import math
from datetime import datetime


def calculate_export_readiness(
    production_quantity,
    quality_confirmed,
    documentation_ready,
    certification_ready,
    packaging_ready,
    transport_ready
):
    """Calculate a preliminary export readiness score."""

    production_quantity = float(production_quantity)

    if (
        not math.isfinite(production_quantity)
        or production_quantity <= 0
    ):
        raise ValueError("Production quantity must be greater than zero.")

    checks = {
        "production": production_quantity > 0,
        "quality": bool(quality_confirmed),
        "documentation": bool(documentation_ready),
        "certification": bool(certification_ready),
        "packaging": bool(packaging_ready),
        "transport": bool(transport_ready)
    }

    weights = {
        "production": 20,
        "quality": 20,
        "documentation": 20,
        "certification": 15,
        "packaging": 15,
        "transport": 10
    }

    score = sum(
        weights[item]
        for item, ready in checks.items()
        if ready
    )

    if score >= 80:
        status = "High Preliminary Readiness"
        recommendation = (
            "Most assessed requirements are in place. "
            "Verify all destination-country requirements "
            "before proceeding with an export transaction."
        )

    elif score >= 50:
        status = "Moderate Preliminary Readiness"
        recommendation = (
            "Some export requirements are in place. "
            "Address the outstanding requirements before exporting."
        )

    else:
        status = "Low Preliminary Readiness"
        recommendation = (
            "Several important requirements are outstanding. "
            "Further preparation is needed before considering export."
        )

    return {
        "production_quantity": production_quantity,
        "checks": checks,
        "readiness_score": score,
        "status": status,
        "recommendation": recommendation
    }


def save_export_assessment(
    db,
    crop_name,
    assessment
):
    """Save an export readiness assessment to the database."""

    crop_name = crop_name.strip()

    if not crop_name:
        raise ValueError("Crop name is required.")

    checks = assessment["checks"]

    db.execute("""
        INSERT INTO export_assessments (
            crop_name,
            production_quantity,
            quality_confirmed,
            documentation_ready,
            certification_ready,
            packaging_ready,
            transport_ready,
            readiness_score
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        crop_name,
        assessment["production_quantity"],
        int(checks["quality"]),
        int(checks["documentation"]),
        int(checks["certification"]),
        int(checks["packaging"]),
        int(checks["transport"]),
        assessment["readiness_score"]
    ))

    db.commit()

    return True


def get_export_assessments(db):
    """Retrieve previously recorded export assessments."""

    return db.execute("""
        SELECT *
        FROM export_assessments
        ORDER BY id DESC
    """).fetchall()