def get_crop_health_guidance(symptoms, severity):
    """
    Provides preliminary guidance based on reported symptoms.

    This is not a confirmed disease diagnosis.
    """

    symptoms_lower = symptoms.lower()

    guidance = (
        "Monitor the crop closely. Record any changes and "
        "consult an agricultural extension officer if symptoms persist."
    )

    if any(word in symptoms_lower for word in [
        "yellow leaves",
        "yellowing",
        "yellow"
    ]):
        guidance = (
            "Yellowing leaves may be associated with nutrient deficiencies, "
            "water stress or disease. Check soil moisture and inspect whether "
            "the yellowing affects older or younger leaves. Seek advice from "
            "an agricultural extension officer."
        )

    elif any(word in symptoms_lower for word in [
        "spots",
        "brown spots",
        "black spots",
        "lesions"
    ]):
        guidance = (
            "Leaf spots may indicate a fungal or bacterial problem. "
            "Inspect affected leaves, avoid unnecessary overhead watering "
            "and seek confirmation from an agricultural extension officer."
        )

    elif any(word in symptoms_lower for word in [
        "wilting",
        "wilt",
        "drooping"
    ]):
        guidance = (
            "Wilting may result from water stress, root damage or disease. "
            "Check soil moisture and inspect the base of affected plants. "
            "Seek professional advice if plants do not recover."
        )

    elif any(word in symptoms_lower for word in [
        "insects",
        "pests",
        "worms",
        "caterpillars",
        "eaten leaves"
    ]):
        guidance = (
            "Inspect the crop for visible insects, larvae and feeding damage. "
            "Check the extent of infestation before considering pest control. "
            "Consult an agricultural extension officer for suitable treatment."
        )

    elif any(word in symptoms_lower for word in [
        "stunted",
        "slow growth",
        "not growing"
    ]):
        guidance = (
            "Poor growth may be associated with soil fertility, water stress, "
            "plant competition or disease. Check growing conditions and seek "
            "agronomic advice."
        )

    if severity == "High":
        guidance += (
            " HIGH PRIORITY: Arrange an urgent inspection by an agricultural "
            "extension officer, particularly if the problem is spreading."
        )

    elif severity == "Moderate":
        guidance += (
            " Continue monitoring the affected area and arrange an inspection "
            "if symptoms worsen."
        )

    return guidance


def save_crop_health_report(
    db,
    farmer_id,
    crop_name,
    location,
    symptoms,
    severity
):
    """
    Saves a farmer's crop health report.
    """

    if not crop_name or not location or not symptoms:
        raise ValueError("Please complete all required fields.")

    if severity not in ["Low", "Moderate", "High"]:
        raise ValueError("Invalid severity level.")

    guidance = get_crop_health_guidance(symptoms, severity)

    cursor = db.execute("""
        INSERT INTO crop_health_reports (
            farmer_id,
            crop_name,
            location,
            symptoms,
            severity,
            guidance
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        farmer_id,
        crop_name,
        location,
        symptoms,
        severity,
        guidance
    ))

    db.commit()

    return cursor.lastrowid


def get_crop_health_reports(db):
    """
    Retrieves crop health reports, newest first.
    """

    reports = db.execute("""
        SELECT
            crop_health_reports.*,
            farmers.full_name AS farmer_name,
            farmers.phone AS farmer_phone

        FROM crop_health_reports

        LEFT JOIN farmers
            ON crop_health_reports.farmer_id = farmers.id

        ORDER BY crop_health_reports.created_at DESC
    """).fetchall()

    return reports

def identify_symptom_categories(symptoms):
    """
    Identifies broad symptom categories from farmer reports.
    A report can belong to more than one category.
    """

    symptoms = symptoms.lower()

    categories = []

    symptom_groups = {
        "Leaf yellowing": [
            "yellow leaves",
            "yellowing",
            "yellow"
        ],

        "Leaf spots": [
            "spots",
            "brown spots",
            "black spots",
            "lesions"
        ],

        "Wilting": [
            "wilting",
            "wilt",
            "drooping"
        ],

        "Pest damage": [
            "insects",
            "pests",
            "worms",
            "caterpillars",
            "eaten leaves"
        ],

        "Poor plant growth": [
            "stunted",
            "slow growth",
            "not growing"
        ]
    }

    for category, keywords in symptom_groups.items():

        if any(keyword in symptoms for keyword in keywords):
            categories.append(category)

    return categories


def detect_crop_outbreaks(db, minimum_farmers=3, days=14):
    """
    Detects potential crop health outbreaks.

    An alert requires:
    - At least three different farmers.
    - The same crop.
    - The same recorded location.
    - A shared symptom category.
    - Reports within the selected time window.

    This identifies suspicious patterns, not confirmed outbreaks.
    """

    reports = db.execute("""
        SELECT
            farmer_id,
            crop_name,
            location,
            symptoms,
            severity,
            created_at

        FROM crop_health_reports

        WHERE farmer_id IS NOT NULL
          AND datetime(created_at) >= datetime('now', ?)

        ORDER BY created_at DESC
    """, (f"-{days} days",)).fetchall()

    outbreak_groups = {}

    for report in reports:

        categories = identify_symptom_categories(
            report["symptoms"]
        )

        if not categories:
            continue

        crop = report["crop_name"].strip().lower()
        location = report["location"].strip().lower()

        for category in categories:

            key = (crop, location, category)

            if key not in outbreak_groups:

                outbreak_groups[key] = {
                    "crop_name": report["crop_name"],
                    "location": report["location"],
                    "symptom_category": category,
                    "farmer_ids": set(),
                    "report_count": 0,
                    "latest_report": report["created_at"],
                    "severity": "Low"
                }

            group = outbreak_groups[key]

            group["farmer_ids"].add(report["farmer_id"])
            group["report_count"] += 1

            severity_order = {
                "Low": 1,
                "Moderate": 2,
                "High": 3
            }

            current_severity = group["severity"]
            reported_severity = report["severity"]

            if (
                severity_order.get(reported_severity, 0)
                > severity_order.get(current_severity, 0)
            ):
                group["severity"] = reported_severity

    alerts = []

    for group in outbreak_groups.values():

        farmer_count = len(group["farmer_ids"])

        if farmer_count >= minimum_farmers:

            group["farmer_count"] = farmer_count

            group["warning"] = (
                "Potential crop health outbreak detected. "
                "Similar symptoms have been reported by "
                "multiple farmers in this location."
            )

            alerts.append(group)

    alerts.sort(
        key=lambda alert: (
            alert["farmer_count"],
            alert["report_count"]
        ),
        reverse=True
    )

    return alerts