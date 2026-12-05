from datetime import date, timedelta


def get_average_supplier_prices(
    db,
    input_name,
    currency="USD",
    max_age_days=90
):

    # STEP 1: DETERMINE THE PRICE EXPIRY DATE

    expiry_date = (
        date.today() - timedelta(days=max_age_days)
    ).isoformat()

    # STEP 2: RETRIEVE VERIFIED, RECENT SUPPLIER PRICES

    prices = db.execute("""
        SELECT *
        FROM input_market_prices

        WHERE input_name = ?
        AND currency = ?
        AND verified = 1
        AND date(price_date) >= date(?)
        AND package_price > 0
        AND package_size > 0

        ORDER BY price_date DESC

    """, (
        input_name,
        currency,
        expiry_date
    )).fetchall()

    # STEP 3: RETURN EMPTY RESULT IF NO PRICES EXIST

    if not prices:

        return []

    # STEP 4: GROUP PRICES BY PACKAGE SIZE AND UNIT

    price_groups = {}

    for item in prices:

        package_key = (
            item["package_size"],
            item["package_unit"],
            item["currency"]
        )

        if package_key not in price_groups:

            price_groups[package_key] = []

        price_groups[package_key].append(item)

    # STEP 5: CALCULATE THE AVERAGE FOR EACH PACKAGE

    results = []

    for package_key, suppliers in price_groups.items():

        package_size = package_key[0]
        package_unit = package_key[1]
        currency = package_key[2]

        supplier_prices = [
            item["package_price"]
            for item in suppliers
        ]

        average_price = (
            sum(supplier_prices) / len(supplier_prices)
        )

        # STEP 6: FIND THE LATEST PRICE DATE

        latest_date = max(
            item["price_date"]
            for item in suppliers
        )

        # STEP 7: COLLECT SUPPLIER INFORMATION

        supplier_details = []

        for item in suppliers:

            supplier_details.append({

                "supplier_name": item["supplier_name"],

                "supplier_location": item["supplier_location"],

                "package_price": item["package_price"],

                "source_name": item["source_name"],

                "source_url": item["source_url"],

                "price_date": item["price_date"]

            })

        # STEP 8: STORE THE CALCULATED RESULT

        results.append({

            "input_name": input_name,

            "package_size": package_size,

            "package_unit": package_unit,

            "currency": currency,

            "average_package_price": round(
                average_price, 2
            ),

            "lowest_price": min(supplier_prices),

            "highest_price": max(supplier_prices),

           "supplier_count": len(set(
    item["supplier_name"].strip().lower()
    for item in suppliers
)),
            "latest_price_date": latest_date,

            "suppliers": supplier_details

        })

    return results