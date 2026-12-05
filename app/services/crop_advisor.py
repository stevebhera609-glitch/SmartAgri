def calculate_crop_score(crop, region, water, soil):

    score = 0

    reasons = []
    risks = []
    advice = []

    # FACTOR 1: FARMING REGION

    suitable_regions = crop["suitable_regions"].split(", ")

    if region in suitable_regions:

        score += 40

        reasons.append(
            "The crop is listed as suitable for your farming region."
        )

    else:

        risks.append(
            "The crop is not listed for your selected farming region."
        )

        advice.append(
            "Consult an agricultural extension officer before selecting this crop."
        )

    # FACTOR 2: WATER AVAILABILITY

    water_requirement = crop["water_requirement"].lower()

    if water == "Reliable":

        score += 30

        reasons.append(
            "Reliable water is available."
        )

    elif water == "Limited":

        if "low" in water_requirement:

            score += 30

            reasons.append(
                "The crop has a relatively low water requirement."
            )

        elif "medium" in water_requirement:

            score += 20

            reasons.append(
                "The crop has a moderate water requirement."
            )

        else:

            risks.append(
                "Limited water may make production difficult."
            )

            advice.append(
                "Prioritise water conservation and check irrigation requirements."
            )

    elif water == "Rainfed":

        if "low" in water_requirement:

            score += 30

            reasons.append(
                "The crop has a relatively low water requirement."
            )

        elif "medium" in water_requirement:

            score += 20

            reasons.append(
                "The crop may be manageable under favourable rainfall."
            )

        else:

            risks.append(
                "The crop may require more water than seasonal rainfall provides."
            )

            advice.append(
                "Consider drought-tolerant varieties and moisture conservation."
            )

    # FACTOR 3: SOIL SUITABILITY

    suitable_soils = crop["suitable_soils"].split(", ")

    if soil in suitable_soils:

        score += 30

        reasons.append(
            "Your selected soil type matches the crop's recorded soil preferences."
        )

    elif "Not verified" in suitable_soils:

        risks.append(
            "Soil suitability information is not yet verified."
        )

        advice.append(
            "Obtain a soil test before investing in production."
        )

    else:

        risks.append(
            "Your soil type is not listed among the crop's recorded preferences."
        )

        advice.append(
            "Confirm soil suitability with an agricultural specialist."
        )

    # ENSURE SCORE REMAINS WITHIN VALID RANGE

    score = max(0, min(score, 100))

    # SEPARATE PRODUCTION RISK ASSESSMENT

    risk_level = "Low"

    # Natural Region V

    if region == "V" and water == "Rainfed":

        risk_level = "High"

        risks.append(
            "Natural Region V has highly variable rainfall. "
            "Rainfed production is exposed to substantial drought risk."
        )

        advice.append(
            "Consider drought-tolerant crops, early planting "
            "when conditions are suitable, and moisture conservation."
        )

    # Natural Region IV

    elif region == "IV" and water == "Rainfed":

        risk_level = "Moderate to High"

        risks.append(
            "Natural Region IV experiences seasonal rainfall "
            "variability and dry spells."
        )

        advice.append(
            "Use water conservation practices and suitable "
            "short-season crop varieties."
        )

    # Limited water

    elif water == "Limited":

        risk_level = "Moderate"

        risks.append(
            "Limited water availability may affect crop development."
        )

        advice.append(
            "Plan irrigation and prioritise efficient water use."
        )

    # Reliable water in a dry region

    elif region in ["IV", "V"] and water == "Reliable":

        risk_level = "Moderate"

        risks.append(
            "Reliable water reduces rainfall dependence, "
            "but water supply interruptions and other production "
            "risks remain possible."
        )

        advice.append(
            "Monitor water availability and maintain an "
            "alternative irrigation plan."
        )

    # CLASSIFY SUITABILITY

    if score >= 90:

        rating = "Highly Suitable"

    elif score >= 70:

        rating = "Moderately Suitable"

    elif score >= 40:

        rating = "Low Suitability"

    else:

        rating = "Not Recommended"

    return {

        "crop_name": crop["crop_name"],

        "score": score,

        "rating": rating,

        "risk_level": risk_level,

        "reasons": reasons,

        "risks": risks,

        "advice": advice,

        "description": crop["description"]

    }


def recommend_crops(db, region, water, soil):

    crops = db.execute("""
    SELECT *
    FROM crops
    WHERE advisor_enabled = 1
""").fetchall()

    recommendations = []

    for crop in crops:

        result = calculate_crop_score(
            crop,
            region,
            water,
            soil
        )

        recommendations.append(result)

    recommendations.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    return recommendations