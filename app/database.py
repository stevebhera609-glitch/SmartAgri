"""SmartAgri SQLite database setup and safe, repeatable migrations."""
from pathlib import Path
import sqlite3

from flask import current_app, g


def get_db():
    """Return one SQLite connection for the current Flask request/context."""
    if "db" not in g:
        database_path = Path(current_app.instance_path) / "smartagri.db"
        database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(database_path, timeout=20)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 20000")
        g.db = connection
    return g.db


def close_db(error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def _columns(db, table):
    return {row["name"] for row in db.execute(f'PRAGMA table_info("{table}")')}


def _add_column_if_missing(db, table, name, definition):
    if name not in _columns(db, table):
        db.execute(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {definition}')


def init_db(app):
    """Create missing tables and migrate older SmartAgri databases safely.

    Existing farmer records, reports, buyer leads and supplier prices are kept.
    The function is safe to run every time the Flask app starts.
    """
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    app.teardown_appcontext(close_db)

    with app.app_context():
        db = get_db()
        db.execute("PRAGMA foreign_keys = ON")

        statements = [
            """CREATE TABLE IF NOT EXISTS farmers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                location TEXT NOT NULL,
                farm_size REAL NOT NULL,
                experience INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS crops (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                crop_name TEXT NOT NULL UNIQUE,
                crop_type TEXT NOT NULL,
                suitable_regions TEXT NOT NULL,
                water_requirement TEXT NOT NULL,
                soil_notes TEXT NOT NULL,
                description TEXT NOT NULL,
                information_source TEXT NOT NULL,
                suitable_soils TEXT NOT NULL DEFAULT 'Not verified',
                advisor_enabled INTEGER NOT NULL DEFAULT 1
            )""",
            """CREATE TABLE IF NOT EXISTS crop_inputs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                crop_name TEXT NOT NULL,
                input_name TEXT NOT NULL,
                quantity_per_hectare REAL NOT NULL,
                unit TEXT NOT NULL,
                unit_price REAL NOT NULL DEFAULT 0,
                price_source TEXT NOT NULL DEFAULT 'Not verified',
                price_date TEXT,
                agronomic_source TEXT NOT NULL DEFAULT 'Not verified',
                notes TEXT,
                verified INTEGER NOT NULL DEFAULT 0
            )""",
            """CREATE TABLE IF NOT EXISTS weather_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                location TEXT NOT NULL,
                temperature REAL, rainfall REAL, humidity REAL, wind_speed REAL,
                weather_condition TEXT, source TEXT NOT NULL,
                recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS market_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                crop_name TEXT NOT NULL, market TEXT NOT NULL,
                demand_level TEXT, supply_level TEXT, price REAL,
                currency TEXT DEFAULT 'USD', opportunity TEXT, risk TEXT,
                source TEXT NOT NULL, report_date TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS buyers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                buyer_name TEXT NOT NULL, country TEXT NOT NULL,
                crop_required TEXT NOT NULL, quantity_required REAL,
                unit TEXT DEFAULT 'tonnes', contact_details TEXT,
                source TEXT NOT NULL, verified INTEGER DEFAULT 0,
                source_url TEXT, last_checked TEXT
            )""",
            """CREATE TABLE IF NOT EXISTS produce_listings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_id INTEGER NOT NULL, crop_name TEXT NOT NULL,
                quantity_available REAL NOT NULL, unit TEXT NOT NULL,
                expected_price REAL, currency TEXT DEFAULT 'USD',
                availability_date TEXT, quality_grade TEXT,
                status TEXT NOT NULL DEFAULT 'Available',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (farmer_id) REFERENCES farmers(id)
            )""",
            """CREATE TABLE IF NOT EXISTS export_assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                crop_name TEXT NOT NULL, production_quantity REAL NOT NULL,
                quality_confirmed INTEGER DEFAULT 0,
                documentation_ready INTEGER DEFAULT 0,
                certification_ready INTEGER DEFAULT 0,
                packaging_ready INTEGER DEFAULT 0,
                transport_ready INTEGER DEFAULT 0,
                readiness_score REAL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS crop_health_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_id INTEGER, crop_name TEXT NOT NULL,
                location TEXT NOT NULL, symptoms TEXT NOT NULL,
                severity TEXT NOT NULL, guidance TEXT,
                status TEXT DEFAULT 'Open',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (farmer_id) REFERENCES farmers(id)
            )""",
            """CREATE TABLE IF NOT EXISTS assistant_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL, response TEXT NOT NULL,
                source TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS input_market_prices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                input_name TEXT NOT NULL, product_specification TEXT,
                package_size REAL NOT NULL, package_unit TEXT NOT NULL,
                package_price REAL NOT NULL, currency TEXT NOT NULL DEFAULT 'USD',
                supplier_name TEXT NOT NULL, supplier_location TEXT,
                source_name TEXT NOT NULL, source_url TEXT,
                price_date TEXT NOT NULL, verified INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
        ]
        for sql in statements:
            db.execute(sql)

        # Migrate databases created by earlier SmartAgri versions.
        _add_column_if_missing(db, "crops", "suitable_soils", "TEXT NOT NULL DEFAULT 'Not verified'")
        _add_column_if_missing(db, "crops", "advisor_enabled", "INTEGER NOT NULL DEFAULT 1")
                # Buyer organisation profile fields
        _add_column_if_missing(db, "buyers", "source_url", "TEXT")
        _add_column_if_missing(db, "buyers", "last_checked", "TEXT")
        _add_column_if_missing(db, "buyers", "organisation_type", "TEXT")
        _add_column_if_missing(db, "buyers", "website", "TEXT")
        _add_column_if_missing(db, "buyers", "email", "TEXT")
        _add_column_if_missing(db, "buyers", "phone", "TEXT")
        _add_column_if_missing(db, "buyers", "location", "TEXT")
        _add_column_if_missing(db, "buyers", "crops_handled", "TEXT")
        _add_column_if_missing(
            db, "buyers", "procurement_status",
            "TEXT NOT NULL DEFAULT 'Unconfirmed'"
        )
        _add_column_if_missing(db, "buyers", "verification_notes", "TEXT")
        
        _add_column_if_missing(db, "produce_listings", "availability_date", "TEXT")
        _add_column_if_missing(db, "produce_listings", "quality_grade", "TEXT")
        _add_column_if_missing(db, "produce_listings", "status", "TEXT NOT NULL DEFAULT 'Available'")

        # Seed crop reference data without overwriting user edits.
        crops = [
            ("Maize", "Cereal", "II, III, IV", "Medium to high", "Soil testing required.", "Important staple crop. Suitability depends on rainfall, variety and management.", "Zimbabwe conservation agriculture guide and FAO fertilizer guidance.", "Sandy, Sandy loam, Loam, Clay"),
            ("Sorghum", "Cereal", "III, IV, V", "Low to medium", "Drainage and soil fertility matter.", "A useful small-grain option in areas with lower and less reliable rainfall.", "Zimbabwe conservation agriculture guide.", "Sandy loam, Loam"),
            ("Pearl Millet", "Cereal", "IV, V", "Low", "Local variety selection recommended.", "Traditional small grain suitable for consideration in dry farming areas.", "Zimbabwe conservation agriculture guide.", "Sandy loam, Loam"),
            ("Finger Millet", "Cereal", "IV, V", "Medium", "Well-prepared soil recommended.", "Traditional grain crop with food and market potential.", "FAO agricultural guidance.", "Loam, Sandy loam"),
            ("Groundnuts", "Legume", "II, III, IV, V", "Medium", "Good drainage recommended.", "Legume crop with food security and income potential.", "Zimbabwe conservation agriculture guide.", "Sandy, Sandy loam"),
            ("Cowpeas", "Legume", "III, IV, V", "Low to medium", "Select locally suitable varieties.", "Legume option for consideration in drier farming areas.", "Zimbabwe conservation agriculture guide.", "Sandy loam, Clay loam"),
            ("Soybeans", "Legume", "II, III", "Medium", "Soil fertility and inoculant requirements matter.", "Commercial legume with food and industrial market potential.", "Zimbabwe conservation agriculture guide.", "Loam, Clay loam, Clay"),
            ("Sunflower", "Oilseed", "II, III, IV", "Low to medium", "Soil fertility should be assessed.", "Oilseed crop with potential commercial value.", "FAO agricultural guidance.", "Not verified"),
            ("Bambara Nuts", "Legume", "I, II, III, IV, V", "Rainfall dependent; confirm local requirements", "Prefers well-drained soils with pH between 5.0 and 6.5.", "Bambara nuts (Nyimo) are a traditional African legume grown by Zimbabwean smallholder farmers.", "AGRITEX Farm Management Handbook - Bambara Groundnut Production", "Well-drained soils"),
        ]
        db.executemany("""INSERT OR IGNORE INTO crops
            (crop_name,crop_type,suitable_regions,water_requirement,soil_notes,description,information_source,suitable_soils)
            VALUES (?,?,?,?,?,?,?,?)""", crops)

        # Advisor eligibility: Bambara is intentionally explorer-only for now.
        db.execute("UPDATE crops SET advisor_enabled = 1 WHERE crop_name <> 'Bambara Nuts'")
        db.execute("UPDATE crops SET advisor_enabled = 0 WHERE crop_name = 'Bambara Nuts'")

        # Seed only the known Sorghum input requirements. Rates are indicative;
        # zero prices remain unpriced until a verified supplier record exists.
        sorghum_inputs = [
            ("Sorghum", "Sorghum seed", 9, "kg", "CTDT Community-Based Seed Production Manual", "Indicative rate. Confirm variety and seed requirements."),
            ("Sorghum", "Compound D basal fertiliser", 200, "kg", "CTDT Community-Based Seed Production Manual", "Indicative rate. Confirm soil fertility before application."),
            ("Sorghum", "Urea top-dressing fertiliser", 100, "kg", "CTDT Community-Based Seed Production Manual", "Indicative rate. Confirm requirements before application."),
        ]
        for crop_name, input_name, qty, unit, source, notes in sorghum_inputs:
            db.execute("""INSERT INTO crop_inputs
                (crop_name,input_name,quantity_per_hectare,unit,unit_price,price_source,price_date,agronomic_source,notes,verified)
                SELECT ?,?,?,?,0,'No supplier price recorded',NULL,?,?,0
                WHERE NOT EXISTS (SELECT 1 FROM crop_inputs WHERE crop_name=? AND input_name=?)""",
                (crop_name,input_name,qty,unit,source,notes,crop_name,input_name))

             # Automatically seed all crop input requirements.
        # Existing records and supplier prices are never overwritten.
        from seed_crop_inputs import CROP_INPUTS

        for crop, input_name, qty, unit, source, source_url, notes in CROP_INPUTS:
            db.execute("""
                INSERT INTO crop_inputs (
                    crop_name, input_name, quantity_per_hectare, unit,
                    unit_price, price_source, price_date,
                    agronomic_source, notes, verified
                )
                SELECT ?, ?, ?, ?, 0, 'No supplier price recorded',
                       NULL, ?, ?, 0
                WHERE NOT EXISTS (
                    SELECT 1 FROM crop_inputs
                    WHERE crop_name = ? AND input_name = ?
                )
            """, (
                crop, input_name, qty, unit,
                f"{source} | {source_url}",
                notes, crop, input_name
            ))
     
        db.execute("CREATE INDEX IF NOT EXISTS idx_produce_listings_crop ON produce_listings(crop_name,status)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_market_prices_input ON input_market_prices(input_name,currency)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_health_reports_date ON crop_health_reports(created_at)")
        db.commit()
