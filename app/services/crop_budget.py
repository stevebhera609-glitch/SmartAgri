import math

from app.services.supplier_price_service import (
    get_average_supplier_prices
)


def calculate_crop_budget(db, crop_name, land_size):

    # STEP 1: VALIDATE FARM SIZE

    try:
        land_size = float(land_size)

    except (ValueError, TypeError):
        raise ValueError("Please enter a valid farm size.")

    if not math.isfinite(land_size) or land_size <= 0:
        raise ValueError("Farm size must be greater than zero.")

    # STEP 2: RETRIEVE CROP REQUIREMENTS

    inputs = db.execute("""
        SELECT *
        FROM crop_inputs
        WHERE crop_name = ?
        ORDER BY input_name
    """, (crop_name,)).fetchall()

    if not inputs:
        return None

    budget_items = []

    total_cost = 0.0

    missing_prices = 0
    missing_price_inputs = []

    # STEP 3: PROCESS EACH REQUIRED INPUT

    for item in inputs:

        application_rate = float(
            item["quantity_per_hectare"]
        )

        required_quantity = application_rate * land_size

        input_verified = bool(item["verified"])

        agronomic_status = (
            "Verified agronomic requirement"
            if input_verified
            else "Indicative planning requirement - confirmation needed"
        )

        # STEP 4: RETRIEVE VERIFIED SUPPLIER PRICES

        price_options = get_average_supplier_prices(
            db,
            item["input_name"],
            currency="USD"
        )

        # Only use packages with compatible measurement units.

        required_unit = item["unit"].strip().lower()

        valid_options = [
            option
            for option in price_options
            if (
                option["package_unit"].strip().lower()
                == required_unit
                and option["package_size"] > 0
            )
        ]

        # STEP 5: HANDLE MISSING PRICES

        if not valid_options:

            missing_prices += 1

            missing_price_inputs.append({
                "input_name": item["input_name"],
                "required_quantity": round(required_quantity, 2),
                "unit": item["unit"]
            })

            budget_items.append({

                "id": item["id"],
                "input_name": item["input_name"],

                "quantity_per_hectare": application_rate,
                "quantity": round(required_quantity, 2),
                "unit": item["unit"],

                "package_size": None,
                "package_unit": None,
                "package_count": None,

                "unit_price": None,
                "estimated_cost": None,
                "currency": "USD",

                "price_source": "No verified supplier price available",
                "price_date": None,

                "supplier_count": 0,
                "suppliers": [],

                "agronomic_source": item["agronomic_source"],
                "input_verified": input_verified,
                "agronomic_verification_status": agronomic_status,

                "supplier_price_verified": False,

                "notes": item["notes"]

            })

            continue

        # STEP 6: CALCULATE PACKAGE REQUIREMENTS

        best_option = None

        for option in valid_options:

            package_count = math.ceil(
                required_quantity / option["package_size"]
            )

            estimated_cost = (
                package_count * option["average_package_price"]
            )

            if (
                best_option is None
                or estimated_cost < best_option["estimated_cost"]
            ):

                best_option = {

                    "option": option,
                    "package_count": package_count,
                    "estimated_cost": estimated_cost

                }

        selected = best_option["option"]

        estimated_cost = best_option["estimated_cost"]

        # STEP 7: IDENTIFY PRICE TYPE

        if selected["supplier_count"] >= 2:

            price_source = (
                "Average of verified supplier prices"
            )

        else:

            price_source = (
                "Observed price from one verified supplier - "
                "not a market average"
            )

        # STEP 8: ADD COST TO THE TOTAL

        total_cost += estimated_cost

        # STEP 9: STORE THE BUDGET ITEM

        budget_items.append({

            "id": item["id"],
            "input_name": item["input_name"],

            "quantity_per_hectare": application_rate,
            "quantity": round(required_quantity, 2),
            "unit": item["unit"],

            "package_size": selected["package_size"],
            "package_unit": selected["package_unit"],
            "package_count": best_option["package_count"],

            "unit_price": selected["average_package_price"],
            "estimated_cost": round(estimated_cost, 2),
            "currency": selected["currency"],

            "price_source": price_source,
            "price_date": selected["latest_price_date"],

            "supplier_count": selected["supplier_count"],
            "suppliers": selected["suppliers"],

            "agronomic_source": item["agronomic_source"],
            "input_verified": input_verified,
            "agronomic_verification_status": agronomic_status,

            "supplier_price_verified": True,

            "notes": item["notes"]

        })

    # STEP 10: CHECK BUDGET COMPLETENESS

    prices_complete = missing_prices == 0

    cost_per_hectare = (
        total_cost / land_size
        if prices_complete
        else None
    )

    # STEP 11: RETURN THE COMPLETE BUDGET

    return {

        "crop_name": crop_name,

        "land_size": land_size,

        "budget_items": budget_items,

        "total_cost": round(total_cost, 2),

        "cost_per_hectare": (
            round(cost_per_hectare, 2)
            if cost_per_hectare is not None
            else None
        ),

        "missing_prices": missing_prices,

        "missing_price_inputs": missing_price_inputs,

        "priced_inputs": len(inputs) - missing_prices,

        "total_inputs": len(inputs),

        "prices_complete": prices_complete

    }