import unittest
from datetime import datetime, timezone

import discount_engine as engine


NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


class DiscountEngineTests(unittest.TestCase):
    def item(self, price=1_000_000, cost=500_000, quantity=1):
        return {
            "product_id": 10, "variant_id": 100, "category": "watch",
            "unit_price": price, "cost_price": cost, "quantity": quantity,
        }

    def rule(self, **overrides):
        data = {
            "id": 1, "campaign_id": 1, "title": "تخفیف آزمایشی",
            "status": "active", "discount_type": "percent",
            "discount_value": 1500, "scope": "variant",
            "target_ids": [100], "allow_stacking": False,
            "requires_code": False, "min_order_amount": 0,
            "min_quantity": 0, "max_discount": 0,
        }
        data.update(overrides)
        return data

    def test_percent_uses_basis_points_and_profit_floor(self):
        quote = engine.calculate(
            [self.item()], [self.rule()],
            settings={"min_profit_amount": 400_000, "min_margin_bps": 1000},
            now=NOW,
        )
        self.assertEqual(quote["item_discount"], 100_000)
        self.assertEqual(quote["final_total"], 900_000)

    def test_missing_cost_allows_discount_from_selling_price(self):
        quote = engine.calculate(
            [self.item(cost=None)], [self.rule()], now=NOW
        )
        self.assertEqual(quote["item_discount"], 150_000)
        self.assertEqual(quote["final_total"], 850_000)
        self.assertEqual(quote["unknown_cost_items"], 1)

    def test_fifteen_percent_uses_selling_price_exactly(self):
        quote = engine.calculate(
            [self.item(price=1_690_000, cost=None)], [self.rule(discount_value=1500)], now=NOW
        )
        self.assertEqual(quote["item_discount"], 253_500)
        self.assertEqual(quote["final_total"], 1_436_500)

    def test_fixed_discount_is_capped_by_maximum(self):
        rule = self.rule(discount_type="fixed", discount_value=300_000, max_discount=80_000)
        quote = engine.calculate([self.item()], [rule], now=NOW)
        self.assertEqual(quote["item_discount"], 80_000)

    def test_expired_rule_is_not_applied(self):
        rule = self.rule(ends_at="2026-12-18T11:59:59+00:00")
        quote = engine.calculate([self.item()], [rule], now=NOW)
        self.assertEqual(quote["discount_total"], 0)

    def test_naive_iso_campaign_dates_are_treated_as_utc(self):
        rule = self.rule(starts_at="2026-12-18T11:59:59")
        quote = engine.calculate([self.item()], [rule], now=NOW)
        self.assertGreater(quote["discount_total"], 0)

    def test_date_only_end_is_treated_as_utc_midnight(self):
        rule = self.rule(ends_at="2026-12-18")
        quote = engine.calculate([self.item()], [rule], now=NOW)
        self.assertEqual(quote["discount_total"], 0)

    def test_new_customer_only_checks_paid_order_flag(self):
        rule = self.rule(new_customer_only=True)
        quote = engine.calculate([self.item()], [rule], customer={"has_paid_order": True}, now=NOW)
        self.assertEqual(quote["discount_total"], 0)

    def test_coupon_auto_campaign_and_shipping_can_stack_when_allowed(self):
        automatic = self.rule(id=1, discount_value=1000, allow_stacking=True)
        coupon = self.rule(
            id=2, discount_type="fixed", discount_value=50_000,
            scope="cart", requires_code=True, code="YALDA15",
            allow_stacking=True,
        )
        shipping = self.rule(
            id=3, scope="shipping", discount_type="percent",
            discount_value=5000, allow_stacking=True,
        )
        quote = engine.calculate(
            [self.item()], [automatic, coupon, shipping],
            shipping_cost=20_000, code="YALDA15", now=NOW,
        )
        self.assertEqual(quote["item_discount"], 100_000)
        self.assertEqual(quote["cart_discount"], 50_000)
        self.assertEqual(quote["shipping_discount"], 10_000)
        self.assertEqual(quote["final_total"], 860_000)

    def test_stacking_is_blocked_without_explicit_permission(self):
        automatic = self.rule(id=1, discount_value=1000, allow_stacking=False)
        coupon = self.rule(
            id=2, discount_type="fixed", discount_value=50_000,
            scope="cart", requires_code=True, code="SAVE50",
            allow_stacking=True,
        )
        quote = engine.calculate(
            [self.item()], [automatic, coupon], code="SAVE50", now=NOW
        )
        self.assertEqual(quote["discount_total"], 100_000)

    def test_shipping_rule_respects_minimum_order(self):
        shipping = self.rule(
            id=5, scope="shipping", discount_type="percent",
            discount_value=10000, min_order_amount=2_000_000,
        )
        quote = engine.calculate(
            [self.item()], [shipping], shipping_cost=30_000, now=NOW
        )
        self.assertEqual(quote["shipping_discount"], 0)

    def test_shipping_rule_respects_new_customer_restriction(self):
        shipping = self.rule(
            id=6, scope="shipping", discount_type="percent",
            discount_value=10000, new_customer_only=True,
        )
        quote = engine.calculate(
            [self.item()], [shipping], shipping_cost=30_000,
            customer={"has_paid_order": True}, now=NOW
        )
        self.assertEqual(quote["shipping_discount"], 0)

    def test_cart_discount_can_include_items_with_unknown_cost(self):
        items = [self.item(), self.item(cost=None, price=500_000)]
        cart_rule = self.rule(
            scope="cart", discount_value=1000, target_ids=[]
        )
        quote = engine.calculate(items, [cart_rule], now=NOW)
        self.assertEqual(quote["cart_discount"], 150_000)
        self.assertEqual(quote["unknown_cost_items"], 1)

    def test_normalizes_persian_digits_and_spacing(self):
        self.assertEqual(engine.normalize_code(" YALDA ۱۲۳ "), "YALDA123")


if __name__ == "__main__":
    unittest.main()
