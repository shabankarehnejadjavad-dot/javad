import tempfile
import unittest
from pathlib import Path

import db


class DiscountDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_db = db.DB
        db.DB = Path(self.temp.name) / "store.db"
        db.init_db()
        self.user_id = 7654321
        self.product_id = db.add_product(
            "محصول تخفیفی", "مدل اصلی", 1_000_000, 5, "test"
        )
        self.variant_id = db.get_variants(self.product_id, active_only=False)[0]["id"]
        db.set_variant_cost_price(self.variant_id, 500_000, self.user_id)
        self.campaign_id = db.create_discount_campaign("کمپین تست", allow_stacking=True)
        db.set_discount_campaign_status(self.campaign_id, "active")
        self.rule_id = db.create_discount_rule(
            self.campaign_id, "کد تست", "percent", 1000, "variant",
            requires_code=True, allow_stacking=True,
            targets=[("variant", self.variant_id)],
        )
        db.create_discount_code(self.campaign_id, self.rule_id, "TEST10", 2, 1)

    def tearDown(self):
        db.DB = self.old_db
        self.temp.cleanup()

    def create_order(self):
        db.add_cart(self.user_id, self.variant_id, 1)
        db.set_cart_discount_code(self.user_id, "test10")
        return db.create_order(self.user_id, {"shipping_cost": 20_000})

    def test_code_discount_is_snapshotted_and_reserved(self):
        order_id = self.create_order()
        order = db.get_order(order_id)
        self.assertEqual(order["total"], 1_000_000)
        self.assertEqual(order["discount_total"], 100_000)
        self.assertEqual(order["final_total"], 920_000)
        with db.connect() as con:
            redemption = con.execute(
                "SELECT status FROM discount_redemptions WHERE order_id=?",
                (order_id,),
            ).fetchone()
        self.assertEqual(redemption["status"], "reserved")

    def test_approval_consumes_reserved_code(self):
        order_id = self.create_order()
        with db.connect() as con:
            con.execute(
                "UPDATE orders SET payment_status='review' WHERE id=?",
                (order_id,),
            )
        self.assertTrue(db.approve_order(order_id))
        with db.connect() as con:
            row = con.execute(
                "SELECT dc.used_count,dr.status FROM discount_codes dc "
                "JOIN discount_redemptions dr ON dr.code_id=dc.id "
                "WHERE dr.order_id=?",
                (order_id,),
            ).fetchone()
        self.assertEqual(row["used_count"], 1)
        self.assertEqual(row["status"], "consumed")

    def test_rejection_releases_reserved_code(self):
        order_id = self.create_order()
        with db.connect() as con:
            con.execute(
                "UPDATE orders SET payment_status='review' WHERE id=?",
                (order_id,),
            )
        self.assertTrue(db.reject_order(order_id))
        with db.connect() as con:
            row = con.execute(
                "SELECT status FROM discount_redemptions WHERE order_id=?",
                (order_id,),
            ).fetchone()
        self.assertEqual(row["status"], "released")


if __name__ == "__main__":
    unittest.main()
