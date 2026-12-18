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
        self.other_user_id = 7654322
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

    def create_order(self, user_id=None):
        user_id = user_id or self.user_id
        db.add_cart(user_id, self.variant_id, 1)
        db.set_cart_discount_code(user_id, "test10")
        return db.create_order(user_id, {"shipping_cost": 20_000})

    def activate_auto_campaign(self, title="کمپین خودکار", **limits):
        campaign_id = db.create_discount_campaign(title, **limits)
        db.set_discount_campaign_status(campaign_id, "active")
        rule_id = db.create_discount_rule(
            campaign_id, title, "percent", 1000, "variant",
            targets=[("variant", self.variant_id)]
        )
        return campaign_id, rule_id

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

    def test_approval_consumes_reserved_code_and_campaign_quota(self):
        order_id = self.create_order()
        with db.connect() as con:
            con.execute(
                "UPDATE orders SET payment_status='review' WHERE id=?",
                (order_id,),
            )
        self.assertTrue(db.approve_order(order_id))
        with db.connect() as con:
            code = con.execute(
                "SELECT dc.used_count,dr.status FROM discount_codes dc "
                "JOIN discount_redemptions dr ON dr.code_id=dc.id "
                "WHERE dr.order_id=?",
                (order_id,),
            ).fetchone()
            campaign = con.execute(
                "SELECT status FROM campaign_redemptions WHERE order_id=?",
                (order_id,),
            ).fetchone()
        self.assertEqual(code["used_count"], 1)
        self.assertEqual(code["status"], "consumed")
        self.assertEqual(campaign["status"], "consumed")

    def test_rejection_releases_reserved_code_and_campaign_quota(self):
        order_id = self.create_order()
        with db.connect() as con:
            con.execute(
                "UPDATE orders SET payment_status='review' WHERE id=?",
                (order_id,),
            )
        self.assertTrue(db.reject_order(order_id))
        with db.connect() as con:
            code = con.execute(
                "SELECT status FROM discount_redemptions WHERE order_id=?",
                (order_id,),
            ).fetchone()
            campaign = con.execute(
                "SELECT status FROM campaign_redemptions WHERE order_id=?",
                (order_id,),
            ).fetchone()
        self.assertEqual(code["status"], "released")
        self.assertEqual(campaign["status"], "released")

    def test_campaign_total_quota_blocks_other_customers_while_reserved(self):
        campaign_id, _ = self.activate_auto_campaign(
            "کمپین تک‌استفاده", max_uses=1
        )
        db.add_cart(self.user_id, self.variant_id, 1)
        first_order = db.create_order(self.user_id, {"shipping_cost": 0})
        db.add_cart(self.other_user_id, self.variant_id, 1)
        quote = db.preview_cart_discount(self.other_user_id)
        self.assertEqual(quote["discount_total"], 0)
        with db.connect() as con:
            row = con.execute(
                "SELECT status FROM campaign_redemptions WHERE campaign_id=? AND order_id=?",
                (campaign_id, first_order),
            ).fetchone()
        self.assertEqual(row["status"], "reserved")

    def test_campaign_per_customer_quota_applies_after_payment(self):
        self.activate_auto_campaign(
            "کمپین یک‌بار برای هر مشتری", max_uses_per_customer=1
        )
        db.add_cart(self.user_id, self.variant_id, 1)
        order_id = db.create_order(self.user_id, {"shipping_cost": 0})
        with db.connect() as con:
            con.execute(
                "UPDATE orders SET payment_status='review' WHERE id=?",
                (order_id,),
            )
        self.assertTrue(db.approve_order(order_id))
        db.add_cart(self.user_id, self.variant_id, 1)
        quote = db.preview_cart_discount(self.user_id)
        self.assertEqual(quote["discount_total"], 0)

    def test_expired_unpaid_order_restores_stock_and_releases_quota(self):
        campaign_id, _ = self.activate_auto_campaign(
            "کمپین منقضی‌شونده", max_uses=1
        )
        db.add_cart(self.user_id, self.variant_id, 1)
        order_id = db.create_order(self.user_id, {"shipping_cost": 0})
        with db.connect() as con:
            con.execute(
                "UPDATE orders SET created_at='2000-01-01T00:00:00+00:00' WHERE id=?",
                (order_id,),
            )
        self.assertEqual(db.expire_unpaid_discount_orders(hours=24), 1)
        self.assertEqual(db.get_order(order_id)["payment_status"], "expired")
        self.assertEqual(db.get_variant(self.variant_id)["stock"], 5)
        with db.connect() as con:
            row = con.execute(
                "SELECT status FROM campaign_redemptions WHERE campaign_id=? AND order_id=?",
                (campaign_id, order_id),
            ).fetchone()
        self.assertEqual(row["status"], "released")

    def test_bundle_discount_uses_sum_of_component_costs(self):
        bundle_product = db.create_product_from_intake(
            "ست آزمایشی", "ست", "ست", "other", {}, "ست", 1_500_000, 0,
            ["fake-image"],
            bundle_components=[
                {"title": "جزء اول", "price": 800_000, "stock": 5},
                {"title": "جزء دوم", "price": 700_000, "stock": 5},
            ],
        )
        variants = db.get_variants(bundle_product, active_only=False)
        bundle = next(v for v in variants if v["title"] == "خرید کل ست")
        components = [v for v in variants if v["id"] != bundle["id"]]
        db.set_variant_cost_price(components[0]["id"], 400_000, self.user_id)
        db.set_variant_cost_price(components[1]["id"], 300_000, self.user_id)
        campaign = db.create_discount_campaign("تخفیف ست")
        db.set_discount_campaign_status(campaign, "active")
        db.create_discount_rule(
            campaign, "تخفیف ست", "percent", 1000, "variant",
            targets=[("variant", bundle["id"])]
        )
        db.add_cart(self.user_id, bundle["id"], 1)
        quote = db.preview_cart_discount(self.user_id)
        self.assertEqual(quote["item_discount"], 150_000)
        order_id = db.create_order(self.user_id, {"shipping_cost": 0})
        item = db.get_order_items(order_id)[0]
        self.assertEqual(item["cost_price_snapshot"], 700_000)

    def test_cost_import_is_atomic_when_one_variant_is_missing(self):
        with self.assertRaises(ValueError):
            db.import_variant_cost_prices([
                (self.variant_id, 250_000),
                (999999, 300_000),
            ], self.user_id)
        self.assertEqual(db.get_variant(self.variant_id)["cost_price"], 500_000)
        self.assertEqual(
            db.import_variant_cost_prices([(self.variant_id, 250_000)], self.user_id),
            1,
        )
        self.assertEqual(db.get_variant(self.variant_id)["cost_price"], 250_000)

    def test_discount_report_counts_only_approved_orders(self):
        order_id = self.create_order()
        self.assertTrue(db.submit_receipt(order_id, self.user_id, "receipt-test"))
        self.assertTrue(db.approve_order(order_id))
        report = db.discount_report()
        row = next(item for item in report if item["campaign_id"] == self.campaign_id)
        self.assertEqual(row["orders_count"], 1)
        self.assertEqual(row["discount_amount"], 100_000)

    def test_coupon_stacks_with_an_automatic_campaign_and_reserves_both(self):
        campaign = db.create_discount_campaign("کمپین خودکار دوم", allow_stacking=True)
        db.set_discount_campaign_status(campaign, "active")
        db.create_discount_rule(
            campaign, "تخفیف خودکار سبد", "percent", 500, "cart",
            allow_stacking=True
        )
        order_id = self.create_order()
        order = db.get_order(order_id)
        self.assertEqual(order["discount_total"], 150_000)
        with db.connect() as con:
            count = con.execute(
                "SELECT COUNT(*) FROM campaign_redemptions WHERE order_id=?",
                (order_id,),
            ).fetchone()[0]
        self.assertEqual(count, 2)

    def test_code_rejects_rule_from_another_campaign(self):
        other_campaign = db.create_discount_campaign("کمپین دیگر")
        with self.assertRaises(ValueError):
            db.create_discount_code(other_campaign, self.rule_id, "WRONGREL")

    def test_expired_order_cannot_accept_a_late_receipt(self):
        order_id = self.create_order()
        with db.connect() as con:
            con.execute(
                "UPDATE orders SET created_at='2000-01-01T00:00:00+00:00' WHERE id=?",
                (order_id,),
            )
        self.assertFalse(db.submit_receipt(order_id, self.user_id, "late-receipt"))
        self.assertEqual(db.get_order(order_id)["payment_status"], "expired")

    def test_campaign_end_must_be_after_start(self):
        with self.assertRaises(ValueError):
            db.create_discount_campaign(
                "زمان‌بندی نامعتبر",
                starts_at="2026-12-30T00:00:00+00:00",
                ends_at="2026-12-20T00:00:00+00:00",
            )

    def test_scheduled_campaign_does_not_apply_before_start(self):
        campaign = db.create_discount_campaign(
            "کمپین آینده", starts_at="2099-01-01T00:00:00+00:00"
        )
        db.set_discount_campaign_status(campaign, "scheduled")
        db.create_discount_rule(
            campaign, "قانون آینده", "percent", 1000, "variant",
            targets=[("variant", self.variant_id)]
        )
        db.add_cart(self.user_id, self.variant_id, 1)
        quote = db.preview_cart_discount(self.user_id)
        self.assertEqual(quote["discount_total"], 0)


if __name__ == "__main__":
    unittest.main()
