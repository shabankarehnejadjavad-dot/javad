import tempfile
import unittest
from pathlib import Path

import db


class OutOfStockVariantReportTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db = db.DB
        db.DB = Path(self.temp_dir.name) / "store.db"
        db.init_db()
        with db.connect() as con:
            product_id = con.execute(
                "INSERT INTO products(title, active) VALUES (?, 1)",
                ("محصول آزمایشی",),
            ).lastrowid
            self.zero_id = con.execute(
                "INSERT INTO variants(product_id, title, price, stock, active) VALUES (?, ?, 1000, 0, 1)",
                (product_id, "تنوع ناموجود"),
            ).lastrowid
            self.available_id = con.execute(
                "INSERT INTO variants(product_id, title, price, stock, active) VALUES (?, ?, 1000, 3, 1)",
                (product_id, "تنوع موجود"),
            ).lastrowid
            self.inactive_id = con.execute(
                "INSERT INTO variants(product_id, title, price, stock, active) VALUES (?, ?, 1000, 0, 0)",
                (product_id, "تنوع غیرفعال"),
            ).lastrowid

    def tearDown(self):
        db.DB = self.original_db
        self.temp_dir.cleanup()

    def test_report_contains_only_active_zero_stock_variants(self):
        report = db.get_out_of_stock_variants()
        self.assertEqual(report["total"], 1)
        self.assertEqual(
            [item["variant_id"] for item in report["items"]],
            [self.zero_id],
        )
        self.assertNotIn(
            self.available_id,
            [item["variant_id"] for item in report["items"]],
        )
        self.assertNotIn(
            self.inactive_id,
            [item["variant_id"] for item in report["items"]],
        )

    def test_report_paginates(self):
        with db.connect() as con:
            product_id = con.execute(
                "INSERT INTO products(title, active) VALUES (?, 1)",
                ("محصول دوم",),
            ).lastrowid
            con.execute(
                "INSERT INTO variants(product_id, title, price, stock, active) VALUES (?, ?, 1000, 0, 1)",
                (product_id, "تنوع دوم"),
            )
        first = db.get_out_of_stock_variants(page=0, page_size=1)
        second = db.get_out_of_stock_variants(page=1, page_size=1)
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
