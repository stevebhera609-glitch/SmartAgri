"""
SmartAgri crop-input seeder
--------------------------
Run from D:\SmartAgri with:
    py seed_crop_inputs.py

This script adds missing crop input requirements to instance/smartagri.db.
It does not overwrite existing crop-input rows or supplier prices.

All rates are indicative planning values, not farm-specific prescriptions.
They must be adjusted using soil tests, crop variety, natural region,
yield target and advice from AGRITEX/qualified agronomists.
"""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "instance" / "smartagri.db"

# Each tuple:
# crop, input, quantity per hectare, unit, source title, source URL, notes
CROP_INPUTS = [
    # MAIZE
    (
        "Maize", "Maize seed", 25, "kg",
        "Agricura - Production Requirements for 1 Hectare of Maize",
        "https://www.agricura.co.zw/wp-content/uploads/2017/11/AGRICURA-1HA-MAIZE-2017.pdf",
        "Indicative 25 kg/ha. Actual seed rate depends on hybrid, seed size, target plant population and natural region."
    ),
    (
        "Maize", "Compound D basal fertiliser", 400, "kg",
        "Agricura - Production Requirements for 1 Hectare of Maize",
        "https://www.agricura.co.zw/wp-content/uploads/2017/11/AGRICURA-1HA-MAIZE-2017.pdf",
        "One published production option uses 400 kg/ha Compound D. Adjust to soil analysis, soil type, natural region and yield target."
    ),
    (
        "Maize", "Ammonium Nitrate top-dressing fertiliser", 400, "kg",
        "Agricura - Production Requirements for 1 Hectare of Maize",
        "https://www.agricura.co.zw/wp-content/uploads/2017/11/AGRICURA-1HA-MAIZE-2017.pdf",
        "Published production option uses 400 kg/ha AN, split-applied. This is not universal; use soil-test and regional guidance."
    ),

    # PEARL MILLET
    (
        "Pearl Millet", "Pearl millet seed", 5, "kg",
        "CTDT - Community-Based Seed Production Manual",
        "https://www.ctdt.co.zw/assets/data/publications/community_based_seed_production_manual.pdf",
        "Midpoint of the manual's 4-6 kg/ha range. Confirm variety and planting method."
    ),
    (
        "Pearl Millet", "Compound D basal fertiliser", 200, "kg",
        "FAO - Fertilizer Use by Crop in Zimbabwe",
        "https://www.fao.org/4/a0395e/a0395e0a.htm",
        "General Zimbabwe recommendation; adapt to soil test and local conditions."
    ),
    (
        "Pearl Millet", "Ammonium Nitrate top-dressing fertiliser", 150, "kg",
        "FAO - Fertilizer Use by Crop in Zimbabwe",
        "https://www.fao.org/4/a0395e/a0395e0a.htm",
        "General Zimbabwe recommendation; timing is around six weeks after emergence. Adapt to soil test and local conditions."
    ),

    # FINGER MILLET
    (
        "Finger Millet", "Finger millet seed", 4, "kg",
        "LFSP - Agronomic Practices: Small Grains Training Manual",
        "https://lfspzwcom.wordpress.com/wp-content/uploads/2017/05/training-manual-small-grains-with-page-numbers.pdf",
        "Midpoint of the published 3-5 kg/ha range. Confirm variety and sowing method."
    ),
    (
        "Finger Millet", "Compound D basal fertiliser", 150, "kg",
        "FAO - Fertilizer Use by Crop in Zimbabwe",
        "https://www.fao.org/4/a0395e/a0395e0a.htm",
        "General Zimbabwe recommendation; adjust using soil analysis."
    ),
    (
        "Finger Millet", "Ammonium Nitrate top-dressing fertiliser", 100, "kg",
        "FAO - Fertilizer Use by Crop in Zimbabwe",
        "https://www.fao.org/4/a0395e/a0395e0a.htm",
        "General Zimbabwe recommendation; application timing is around four to six weeks after emergence."
    ),

    # GROUNDNUTS
    (
        "Groundnuts", "Groundnut seed", 100, "kg",
        "Agricura - Production Guideline for 1 Hectare of Groundnuts",
        "https://agricura.co.zw/wp-content/uploads/2017/11/AGRICURA-1HA-GROUNDNUTS-2017.pdf",
        "Approximate seed requirement; actual rate varies with variety, seed size, spacing and germination."
    ),
    (
        "Groundnuts", "Compound L basal fertiliser", 150, "kg",
        "N2Africa - Better Groundnut through Good Agricultural Practices: Zimbabwe",
        "https://biblio.iita.org/documents/U14BkN2AfricaGroundnutZimbabweNothomNodev.pdf-eb5cb9a77fd72e74fdfa93951ea92fb7.pdf",
        "The guide gives 150 kg/ha Compound L as one option, or 225 kg/ha SSP. Choose based on soil test; do not treat both as cumulative."
    ),
    (
        "Groundnuts", "Gypsum", 200, "kg",
        "N2Africa - Better Groundnut through Good Agricultural Practices: Zimbabwe",
        "https://biblio.iita.org/documents/U14BkN2AfricaGroundnutZimbabweNothomNodev.pdf-eb5cb9a77fd72e74fdfa93951ea92fb7.pdf",
        "Planning minimum from the guide's 200-400 kg/ha range for sandy soils; apply near flowering/pegging as locally advised."
    ),

    # COWPEAS
    (
        "Cowpeas", "Cowpea seed", 30, "kg",
        "N2Africa - Cowpea Production Guide for Zimbabwe",
        "https://n2africa.org/sites/default/files/290%20N2Africa%20Zimbabwe%20cowpea%20booklet_0.pdf",
        "Indicative midpoint of the 20-40 kg/ha rate shown for IT18. Other varieties and plant types may require different rates."
    ),
    (
        "Cowpeas", "Compound D basal fertiliser", 150, "kg",
        "FAO - Fertilizer Use by Crop in Zimbabwe",
        "https://www.fao.org/4/a0395e/a0395e0a.htm",
        "General Zimbabwe recommendation. Cowpea is commonly low-input; avoid unnecessary nitrogen and adjust to soil test."
    ),

    # SOYBEANS
    (
        "Soybeans", "Soybean seed", 100, "kg",
        "FarmitAgro - Soybean Production Requirements for 1 Hectare",
        "https://farmitagro.co.zw/files/FARMITAGRO-1HA-SOYABEAN.pdf",
        "Approximate 100 kg/ha; variety, seed size, germination and target plant population affect the actual rate."
    ),
    (
        "Soybeans", "Compound C basal fertiliser", 300, "kg",
        "FarmitAgro - Soybean Production Requirements for 1 Hectare",
        "https://farmitagro.co.zw/files/FARMITAGRO-1HA-SOYABEAN.pdf",
        "Published production guide rate. Confirm formulation and soil-test recommendation before application."
    ),
    (
        "Soybeans", "Rhizobium inoculant", 0.1, "kg",
        "Zimbabwe Fertilizer Company - Soybean Production Guidelines",
        "https://zfc.co.zw/wp-content/uploads/2020/04/soyabeanproductionguidelines.pdf",
        "Guide states 100 g inoculant per 100 kg seed. Quantity here assumes 100 kg seed/ha; check product label and expiry."
    ),

    # SUNFLOWER
    (
        "Sunflower", "Sunflower seed", 5, "kg",
        "Agribusiness Zimbabwe - How to Grow Sunflowers",
        "https://agribusiness.co.zw/blog/how-to-grow-sunflowers-a-guide-for-farmers",
        "Midpoint of the 4-6 kg/ha treated-seed range. Planting method, variety and target plant population affect rate."
    ),
    (
        "Sunflower", "Compound L basal fertiliser", 250, "kg",
        "FAO - Fertilizer Use by Crop in Zimbabwe",
        "https://www.fao.org/4/a0395e/a0395e0a.htm",
        "General Zimbabwe recommendation. The FAO table lists Compound L at 250 kg/ha; adjust by soil test and local conditions."
    ),
    (
        "Sunflower", "Ammonium Nitrate top-dressing fertiliser", 150, "kg",
        "FAO - Fertilizer Use by Crop in Zimbabwe",
        "https://www.fao.org/4/a0395e/a0395e0a.htm",
        "General Zimbabwe recommendation. Boron is important for sunflower, but any boron application must be based on soil/plant diagnosis and product guidance."
    ),

    # BAMBARA NUTS
    (
        "Bambara Nuts", "Bambara nut seed", 27, "kg",
        "Zimbabwe Farm Management Handbook - Bambara Groundnut Production",
        "https://news.pindula.co.zw/wp-content/uploads/2023/02/Zimbabwe-Farm-Management-Handbook-Agritex.pdf",
        "LOW-END planning value only. The handbook gives a very wide 27-135 kg/ha range depending on seed size. The farmer must select the rate for the actual landrace/seed size; do not treat 27 kg/ha as universal."
    ),
]


def main():
    if not DB_PATH.exists():
        raise SystemExit(
            f"Database not found: {DB_PATH}\n"
            "Run this script from the SmartAgri project after the app has created its database."
        )

    db = sqlite3.connect(DB_PATH)
    try:
        db.row_factory = sqlite3.Row

        table = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='crop_inputs'"
        ).fetchone()
        if not table:
            raise SystemExit(
                "The crop_inputs table does not exist. Start SmartAgri once to initialise the database, then rerun this script."
            )

        required_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(crop_inputs)")
        }
        expected_columns = {
            "crop_name", "input_name", "quantity_per_hectare", "unit",
            "unit_price", "price_source", "price_date",
            "agronomic_source", "notes", "verified"
        }
        missing = expected_columns - required_columns
        if missing:
            raise SystemExit(
                "The crop_inputs table is missing expected columns: "
                + ", ".join(sorted(missing))
            )

        added = 0
        skipped = 0

        for crop, input_name, qty, unit, source, source_url, notes in CROP_INPUTS:
            exists = db.execute(
                """
                SELECT 1 FROM crop_inputs
                WHERE crop_name = ? AND input_name = ?
                LIMIT 1
                """,
                (crop, input_name),
            ).fetchone()

            if exists:
                skipped += 1
                continue

            db.execute(
                """
                INSERT INTO crop_inputs (
                    crop_name, input_name, quantity_per_hectare, unit,
                    unit_price, price_source, price_date,
                    agronomic_source, notes, verified
                )
                VALUES (?, ?, ?, ?, 0, 'No supplier price recorded', NULL, ?, ?, 0)
                """,
                (
                    crop, input_name, qty, unit,
                    f"{source} | {source_url}",
                    notes,
                ),
            )
            added += 1

        db.commit()

        print("CROP INPUT SEEDING COMPLETED")
        print(f"Database: {DB_PATH}")
        print(f"New requirements added: {added}")
        print(f"Existing requirements left unchanged: {skipped}")

        print("\nRequirements now recorded by crop:")
        rows = db.execute(
            """
            SELECT crop_name, COUNT(*) AS item_count
            FROM crop_inputs
            GROUP BY crop_name
            ORDER BY crop_name
            """
        ).fetchall()
        for row in rows:
            print(f"- {row['crop_name']}: {row['item_count']} input items")

        print(
            "\nAll new rows are unverified and have no supplier price. "
            "The budget planner should therefore show quantities and clearly "
            "identify missing prices rather than inventing costs."
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
