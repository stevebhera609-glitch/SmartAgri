"""Dependency-light checks for core SmartAgri calculations and matching."""
import sqlite3
import unittest

from app.services.buyer_matching import add_buyer, add_produce_listing, match_listing_to_buyers
from app.services.investment_calculator import calculate_investment
from app.services.export_readiness import calculate_export_readiness


class SmartAgriServiceTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE farmers (id INTEGER PRIMARY KEY, full_name TEXT, phone TEXT, location TEXT);
            CREATE TABLE buyers (
                id INTEGER PRIMARY KEY AUTOINCREMENT, buyer_name TEXT, country TEXT,
                crop_required TEXT, quantity_required REAL, unit TEXT,
                contact_details TEXT, source TEXT, verified INTEGER,
                source_url TEXT, last_checked TEXT, organisation_type TEXT, website TEXT, email TEXT, phone TEXT, location TEXT, crops_handled TEXT, procurement_status TEXT, verification_notes TEXT
            );
            CREATE TABLE produce_listings (
                id INTEGER PRIMARY KEY AUTOINCREMENT, farmer_id INTEGER,
                crop_name TEXT, quantity_available REAL, unit TEXT,
                expected_price REAL, currency TEXT, availability_date TEXT,
                quality_grade TEXT, status TEXT DEFAULT 'Available'
            );
            INSERT INTO farmers VALUES (1, 'Test Farmer', '000', 'Chiredzi');
        """)

    def tearDown(self):
        self.db.close()

    def test_buyer_match_checks_tonnes_against_kg(self):
        add_buyer(self.db, 'Buyer A', 'Zambia', 'Maize', 5000, 'kg', 'contact', 'Test source')
        add_produce_listing(self.db, 1, 'Maize', 6, 'tonnes')
        matches = match_listing_to_buyers(self.db, 1)
        self.assertEqual(len(matches), 1)
        self.assertTrue(matches[0]['quantity_compatible'])

    def test_buyer_is_not_automatically_verified(self):
        add_buyer(self.db, 'Buyer B', 'South Africa', 'Sorghum', 5, 'tonnes', 'contact', 'Directory')
        row = self.db.execute('SELECT verified FROM buyers').fetchone()
        self.assertEqual(row['verified'], 0)

    def test_investment_calculation(self):
        result = calculate_investment(2, 100, 200, 50, 80, 70, 0, 2, 300)
        self.assertEqual(result['total_investment'], 500)
        self.assertEqual(result['expected_harvest'], 4)
        self.assertEqual(result['expected_revenue'], 1200)
        self.assertEqual(result['estimated_profit'], 700)

    def test_export_readiness_is_preliminary_score(self):
        result = calculate_export_readiness(10, True, True, False, True, False)
        self.assertEqual(result['readiness_score'], 75)
        self.assertIn('Preliminary', result['status'])


if __name__ == '__main__':
    unittest.main()

