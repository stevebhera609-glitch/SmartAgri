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
    """, (crop_name,)).fetchall()

    if not inputs:
        return None

    budget_items = []

    total_cost = 0

    missing_prices = 0

    # STEP 3: PROCESS EACH REQUIRED INPUT

    for item in inputs:

        required_quantity = (
            item["quantity_per_hectare"] * land_size
        )

        # STEP 4: RETRIEVE VERIFIED SUPPLIER PRICES

        price_options = get_average_supplier_prices(
            db,
            item["input_name"],
            currency="USD"
        )

        # Only use packages measured in the required unit.

        valid_options = [

            option

            for option in price_options

            if option["package_unit"].lower() == item["unit"].lower()
            and option["package_size"] > 0

        ]

        # STEP 5: HANDLE MISSING PRICES

        if not valid_options:

            missing_prices += 1

            budget_items.append({

                "id": item["id"],
                "input_name": item["input_name"],
                "quantity": required_quantity,
                "unit": item["unit"],

                "package_size": None,
                "package_count": None,

                "unit_price": None,
                "estimated_cost": None,

                "price_source": "No verified supplier price available",
                "price_date": None,
                "supplier_count": 0,
                "suppliers": [],

                "agronomic_source": item["agronomic_source"],
                "input_verified": bool(item["verified"]),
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

            price_source = "Average of verified supplier prices"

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

            "quantity": required_quantity,
            "unit": item["unit"],

            "package_size": selected["package_size"],
            "package_count": best_option["package_count"],

            "unit_price": selected["average_package_price"],
            "estimated_cost": estimated_cost,

            "price_source": price_source,
            "price_date": selected["latest_price_date"],

            "supplier_count": selected["supplier_count"],
            "suppliers": selected["suppliers"],

            "agronomic_source": item["agronomic_source"],
            "input_verified": bool(item["verified"]),
            "supplier_price_verified": True,
            "notes": item["notes"]

        })

    # STEP 10: CHECK BUDGET COMPLETENESS

    prices_complete = missing_prices == 0

    if prices_complete:

        cost_per_hectare = total_cost / land_size

    else:

        cost_per_hectare = None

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

        "prices_complete": prices_complete

    }