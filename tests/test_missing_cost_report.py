import tempfile
import unittest
from pathlib import Path

import db


class MissingCostVariantReportTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db = db.DB
        db.DB = Path(self.temp_dir.name) / "store.db"
        db.init_db()
        with db.connect() as con:
            self.product_id = con.execute(
                "INSERT INTO products(title, active) VALUES (?, 1)",
                ("محصول آزمایشی",),
            ).lastrowid
            self.missing_id = con.execute(
                "INSERT INTO variants(product_id, title, price, cost_price, stock, active) VALUES (?, ?, 1000, NULL, 5, 1)",
                (self.product_id, "بدون قیمت خرید"),
            ).lastrowid
            self.known_id = con.execute(
                "INSERT INTO variants(product_id, title, price, cost_price, stock, active) VALUES (?, ?, 1000, 400, 5, 1)",
                (self.product_id, "قیمت خریددار"),
            ).lastrowid
            self.inactive_id = con.execute(
                "INSERT INTO variants(product_id, title, price, cost_price, stock, active) VALUES (?, ?, 1000, NULL, 5, 0)",
                (self.product_id, "تنوع غیرفعال"),
            ).lastrowid
            self.bundle_id = con.execute(
                "INSERT INTO variants(product_id, title, price, cost_price, stock, active) VALUES (?, ?, 1800, NULL, 5, 1)",
                (self.product_id, "ست آزمایشی"),
            ).lastrowid
            con.execute(
                "INSERT INTO variant_bundle_components(bundle_variant_id, component_variant_id, quantity) VALUES (?, ?, 1)",
                (self.bundle_id, self.missing_id),
            )

    def tearDown(self):
        db.DB = self.original_db
        self.temp_dir.cleanup()

    def test_report_lists_missing_cost_and_bundle_component(self):
        report = db.get_missing_cost_variants()
        ids = [item["variant_id"] for item in report["items"]]
        self.assertIn(self.missing_id, ids)
        self.assertNotIn(self.known_id, ids)
        self.assertNotIn(self.inactive_id, ids)
        self.assertNotIn(self.bundle_id, ids)
        item = next(x for x in report["items"] if x["variant_id"] == self.missing_id)
        self.assertIn("جزء ست", item["usage_note"])

    def test_report_paginates(self):
        with db.connect() as con:
            con.execute(
                "INSERT INTO variants(product_id, title, price, cost_price, stock, active) VALUES (?, ?, 1000, NULL, 5, 1)",
                (self.product_id, "تنوع دوم بدون قیمت"),
            )
        first = db.get_missing_cost_variants(page=0, page_size=1)
        second = db.get_missing_cost_variants(page=1, page_size=1)
        self.assertEqual(first["total"], 2)
        self.assertEqual(first["pages"], 2)
        self.assertEqual(len(first["items"]), 1)
        self.assertEqual(len(second["items"]), 1)
        self.assertNotEqual(
            first["items"][0]["variant_id"],
            second["items"][0]["variant_id"],
        )


if __name__ == "__main__":
    unittest.main()
