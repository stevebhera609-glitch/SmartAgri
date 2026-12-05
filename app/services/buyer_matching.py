"""Farmer marketplace and potential international buyer matching."""

from datetime import date
import math


def _clean(value):
    return (value or "").strip()


def _positive_number(value, label, allow_none=False):
    if allow_none and value in (None, ""):
        return None

    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"Enter a valid {label}.")

    if not math.isfinite(number) or number <= 0:
        raise ValueError(
            f"{label.capitalize()} must be greater than zero."
        )

    return number


def add_buyer(
    db, buyer_name, country, crop_required, quantity_required,
    unit, contact_details="", source="", verified=False,
    source_url=None, last_checked=None,
    organisation_type=None, website=None,
    email=None, phone=None, location=None,
    crops_handled=None, procurement_status="Unconfirmed",
    verification_notes=None
):
    """Save a potential buyer and its organisation profile."""

    buyer_name = _clean(buyer_name)
    country = _clean(country)
    crop_required = _clean(crop_required)
    unit = _clean(unit)
    contact_details = _clean(contact_details)
    source = _clean(source)

    source_url = _clean(source_url) or None
    organisation_type = _clean(organisation_type) or None
    website = _clean(website) or None
    email = _clean(email) or None
    phone = _clean(phone) or None
    location = _clean(location) or None
    verification_notes = _clean(verification_notes) or None

    crops_handled = _clean(crops_handled) or crop_required

    procurement_status = (
        _clean(procurement_status) or "Unconfirmed"
    )

    if not buyer_name or not country or not crop_required:
        raise ValueError(
            "Buyer name, country and required crop are compulsory."
        )

    if not unit or not source:
        raise ValueError(
            "Quantity unit and information source are compulsory."
        )

    if not any([contact_details, website, email, phone]):
        raise ValueError(
            "Provide at least one public contact method: "
            "website, email, phone or contact details."
        )

    quantity = _positive_number(
        quantity_required,
        "required quantity",
        allow_none=True
    )

    if source_url and not source_url.lower().startswith(
        ("https://", "http://")
    ):
        raise ValueError(
            "Source website must begin with http:// or https://."
        )

    if website and not website.lower().startswith(
        ("https://", "http://")
    ):
        raise ValueError(
            "Organisation website must begin with http:// or https://."
        )

    allowed_statuses = {
        "Unconfirmed",
        "Potential procurement",
        "Active procurement"
    }

    if procurement_status not in allowed_statuses:
        raise ValueError("Invalid procurement status.")

    db.execute(
        """INSERT INTO buyers (
            buyer_name,
            country,
            crop_required,
            quantity_required,
            unit,
            contact_details,
            source,
            verified,
            source_url,
            last_checked,
            organisation_type,
            website,
            email,
            phone,
            location,
            crops_handled,
            procurement_status,
            verification_notes
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            buyer_name,
            country,
            crop_required,
            quantity,
            unit,
            contact_details,
            source,
            1 if verified else 0,
            source_url,
            _clean(last_checked) or date.today().isoformat(),
            organisation_type,
            website,
            email,
            phone,
            location,
            crops_handled,
            procurement_status,
            verification_notes
        )
    )

    db.commit()
    return True


def get_buyers(db):
    return db.execute(
        """SELECT * FROM buyers
        ORDER BY verified DESC, buyer_name COLLATE NOCASE"""
    ).fetchall()


def match_buyers(db, crop_name):
    crop_name = _clean(crop_name)

    if not crop_name:
        return []

    return db.execute(
        """SELECT * FROM buyers
        WHERE LOWER(TRIM(crop_required)) = LOWER(TRIM(?))
        ORDER BY verified DESC, buyer_name COLLATE NOCASE""",
        (crop_name,)
    ).fetchall()


def add_produce_listing(
    db, farmer_id, crop_name, quantity_available, unit,
    expected_price=None, currency="USD",
    availability_date=None, quality_grade=""
):
    crop_name = _clean(crop_name)
    unit = _clean(unit)
    currency = (_clean(currency) or "USD").upper()
    quality_grade = _clean(quality_grade)

    if not crop_name or not unit:
        raise ValueError("Crop and quantity unit are required.")

    try:
        farmer_id = int(farmer_id)
    except (TypeError, ValueError):
        raise ValueError("Select a registered farmer.")

    if not db.execute(
        "SELECT 1 FROM farmers WHERE id=?",
        (farmer_id,)
    ).fetchone():
        raise ValueError("Registered farmer not found.")

    quantity = _positive_number(
        quantity_available,
        "available quantity"
    )

    price = None

    if expected_price not in (None, ""):
        try:
            price = float(expected_price)
        except (TypeError, ValueError):
            raise ValueError("Enter a valid expected price.")

        if not math.isfinite(price) or price < 0:
            raise ValueError("Expected price cannot be negative.")

    db.execute(
        """INSERT INTO produce_listings (
            farmer_id, crop_name, quantity_available, unit,
            expected_price, currency, availability_date,
            quality_grade, status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Available')""",
        (
            farmer_id,
            crop_name,
            quantity,
            unit,
            price,
            currency,
            _clean(availability_date) or None,
            quality_grade
        )
    )

    db.commit()
    return True


def get_produce_listings(db):
    return db.execute(
        """SELECT p.*, f.full_name, f.phone, f.location
        FROM produce_listings p
        JOIN farmers f ON f.id=p.farmer_id
        WHERE p.status='Available'
        ORDER BY p.created_at DESC, p.id DESC"""
    ).fetchall()


def _quantity_in_kg(value, unit):
    """Convert only units with an unambiguous mass conversion."""

    normalized = _clean(unit).lower()

    if normalized in {"kg", "kgs", "kilogram", "kilograms"}:
        return float(value)

    if normalized in {
        "tonne", "tonnes", "t", "metric ton", "metric tons"
    }:
        return float(value) * 1000

    if normalized in {"g", "gram", "grams"}:
        return float(value) / 1000

    return None


def match_listing_to_buyers(db, listing_id):
    """Match farmer produce to buyers by crop and quantity."""

    listing = db.execute(
        """SELECT * FROM produce_listings
        WHERE id=? AND status='Available'""",
        (listing_id,)
    ).fetchone()

    if listing is None:
        return []

    buyers = db.execute(
        """SELECT * FROM buyers
        WHERE LOWER(TRIM(crop_required))=LOWER(TRIM(?))
        ORDER BY verified DESC, buyer_name COLLATE NOCASE""",
        (listing["crop_name"],)
    ).fetchall()

    available_kg = _quantity_in_kg(
        listing["quantity_available"],
        listing["unit"]
    )

    results = []

    for row in buyers:
        buyer = dict(row)

        required = buyer.get("quantity_required")

        required_kg = (
            _quantity_in_kg(required, buyer.get("unit"))
            if required is not None else None
        )

        if required is None:
            quantity_status = "Buyer quantity not specified"
            quantity_compatible = None

        elif available_kg is None or required_kg is None:

            same_unit = (
                _clean(listing["unit"]).lower()
                == _clean(buyer.get("unit")).lower()
            )

            if same_unit:
                quantity_compatible = (
                    float(listing["quantity_available"])
                    >= float(required)
                )

                quantity_status = (
                    "Sufficient quantity"
                    if quantity_compatible
                    else "Partial quantity — buyer requires more"
                )

            else:
                quantity_compatible = None
                quantity_status = (
                    "Unit conversion required — compare manually"
                )

        else:
            quantity_compatible = available_kg >= required_kg

            quantity_status = (
                "Sufficient quantity"
                if quantity_compatible
                else "Partial quantity — buyer requires more"
            )

        buyer["quantity_status"] = quantity_status
        buyer["quantity_compatible"] = quantity_compatible

        buyer["verification_status"] = (
            "Verified buyer"
            if buyer.get("verified")
            else "Potential buyer — not yet verified"
        )

        buyer["unit_match"] = (
            "Same unit"
            if _clean(listing["unit"]).lower()
            == _clean(buyer.get("unit")).lower()
            else (
                "Convertible mass units"
                if available_kg is not None and required_kg is not None
                else "Manual comparison required"
            )
        )

        results.append(buyer)

    return results