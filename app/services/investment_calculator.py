def calculate_investment(
    land_size,
    seed_cost,
    fertiliser_cost,
    chemical_cost,
    labour_cost,
    land_preparation_cost,
    other_costs,
    expected_yield_per_hectare,
    selling_price_per_tonne
):

    # STEP 1: COLLECT ALL COSTS
    costs = [
        seed_cost,
        fertiliser_cost,
        chemical_cost,
        labour_cost,
        land_preparation_cost,
        other_costs
    ]

    # STEP 2: VALIDATE INPUTS
    if land_size <= 0:
        raise ValueError("Land size must be greater than zero.")

    if any(cost < 0 for cost in costs):
        raise ValueError("Production costs cannot be negative.")

    if expected_yield_per_hectare < 0:
        raise ValueError("Expected yield cannot be negative.")

    if selling_price_per_tonne < 0:
        raise ValueError("Selling price cannot be negative.")

    # STEP 3: CALCULATE TOTAL INVESTMENT
    total_investment = sum(costs)

    # STEP 4: CALCULATE EXPECTED HARVEST
    expected_harvest = (
        land_size * expected_yield_per_hectare
    )

    # STEP 5: CALCULATE EXPECTED REVENUE
    expected_revenue = (
        expected_harvest * selling_price_per_tonne
    )

    # STEP 6: CALCULATE ESTIMATED PROFIT OR LOSS
    estimated_profit = (
        expected_revenue - total_investment
    )

    # STEP 7: CALCULATE BREAK-EVEN PRICE
    if expected_harvest > 0:
        break_even_price = (
            total_investment / expected_harvest
        )
    else:
        break_even_price = None

    # STEP 8: CALCULATE RETURN ON INVESTMENT
    if total_investment > 0:
        roi = (
            estimated_profit / total_investment
        ) * 100
    else:
        roi = None

    # STEP 9: CALCULATE COST PER HECTARE
    cost_per_hectare = (
        total_investment / land_size
    )

    # STEP 10: DETERMINE FINANCIAL OUTCOME
    if estimated_profit > 0:
        financial_status = "Profitable"

    elif estimated_profit < 0:
        financial_status = "Loss"

    else:
        financial_status = "Break-even"

    # STEP 11: RETURN RESULTS
    return {
        "total_investment": total_investment,
        "expected_harvest": expected_harvest,
        "expected_revenue": expected_revenue,
        "estimated_profit": estimated_profit,
        "break_even_price": break_even_price,
        "roi": roi,
        "cost_per_hectare": cost_per_hectare,
        "financial_status": financial_status
    }
