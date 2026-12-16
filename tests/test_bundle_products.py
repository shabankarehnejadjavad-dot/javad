import tempfile
import unittest
from pathlib import Path

import db


class BundleProductTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_db = db.DB
        db.DB = Path(self.temp_dir.name) / "store.db"
        db.init_db()
        self.user_id = 987654321

    def tearDown(self):
        db.DB = self.old_db
        self.temp_dir.cleanup()

    def make_bundle(self, stocks=(1, 1, 1)):
        components = [
            {"title": "ساعت", "price": 2_000_000, "stock": stocks[0]},
            {"title": "دستبند", "price": 500_000, "stock": stocks[1]},
            {"title": "انگشتر", "price": 300_000, "stock": stocks[2]},
        ]
        product_id = db.create_product_from_intake(
            title="ست آزمایشی",
            description="",
            original_caption="test",
            category="watch",
            attributes={},
            variant_title="پیش‌فرض",
            price=2_600_000,
            stock=0,
            image_file_ids=["test-image-id"],
            bundle_components=components,
        )
        variants = db.get_variants(product_id)
        by_title = {item["title"]: item for item in variants}
        return (
            by_title["فقط ساعت"]["id"],
            by_title["فقط دستبند"]["id"],
            by_title["فقط انگشتر"]["id"],
            by_title["خرید کل ست"]["id"],
        )

    def stock(self, variant_id):
        return db.get_variant(variant_id)["stock"]

    def mark_payment_for_review(self, order_id):
        with db.connect() as con:
            con.execute(
                "UPDATE orders SET payment_status = 'review' WHERE id = ?",
                (order_id,),
            )

    def test_buying_one_component_only_changes_that_component(self):
        watch_id, bracelet_id, ring_id, _ = self.make_bundle()
        db.add_cart(self.user_id, watch_id, 1)
        order_id = db.create_order(self.user_id, {})
        self.assertEqual(self.stock(watch_id), 0)
        self.assertEqual(self.stock(bracelet_id), 1)
        self.assertEqual(self.stock(ring_id), 1)

        self.mark_payment_for_review(order_id)
        self.assertTrue(db.reject_order(order_id))
        self.assertEqual(self.stock(watch_id), 1)
        self.assertEqual(self.stock(bracelet_id), 1)
        self.assertEqual(self.stock(ring_id), 1)
        self.assertFalse(db.reject_order(order_id))
        self.assertEqual(self.stock(watch_id), 1)

    def test_buying_complete_bundle_changes_all_components(self):
        watch_id, bracelet_id, ring_id, bundle_id = self.make_bundle()
        db.add_cart(self.user_id, bundle_id, 1)
        order_id = db.create_order(self.user_id, {})
        self.assertEqual(self.stock(watch_id), 0)
        self.assertEqual(self.stock(bracelet_id), 0)
        self.assertEqual(self.stock(ring_id), 0)

        self.mark_payment_for_review(order_id)
        self.assertTrue(db.reject_order(order_id))
        self.assertEqual(self.stock(watch_id), 1)
        self.assertEqual(self.stock(bracelet_id), 1)
        self.assertEqual(self.stock(ring_id), 1)

    def test_mixed_component_and_bundle_cannot_overdraw_shared_stock(self):
        watch_id, bracelet_id, ring_id, bundle_id = self.make_bundle()
        db.add_cart(self.user_id, watch_id, 1)
        db.add_cart(self.user_id, bundle_id, 1)

        with self.assertRaises(ValueError):
            db.create_order(self.user_id, {})

        self.assertEqual(self.stock(watch_id), 1)
        self.assertEqual(self.stock(bracelet_id), 1)
        self.assertEqual(self.stock(ring_id), 1)
        with db.connect() as con:
            count = con.execute(
                "SELECT COUNT(*) FROM carts WHERE user_id = ?",
                (self.user_id,),
            ).fetchone()[0]
        self.assertEqual(count, 2)

    def test_duplicate_component_names_are_rejected(self):
        with self.assertRaises(ValueError):
            db.create_product_from_intake(
                title="ست تکراری",
                description="",
                original_caption="test",
                category="other",
                attributes={},
                variant_title="پیش‌فرض",
                price=1000,
                stock=0,
                image_file_ids=["test-image-id"],
                bundle_components=[
                    {"title": "ساعت", "price": 700, "stock": 1},
                    {"title": " ساعت ", "price": 300, "stock": 1},
                ],
            )
        with db.connect() as con:
            count = con.execute(
                "SELECT COUNT(*) FROM products WHERE title = ?",
                ("ست تکراری",),
            ).fetchone()[0]
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
