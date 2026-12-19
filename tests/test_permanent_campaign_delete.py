import sqlite3
import unittest
from unittest.mock import patch

import db


class PermanentCampaignDeleteTests(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys=ON")
        self.con.executescript("""
        CREATE TABLE discount_campaigns(id INTEGER PRIMARY KEY, title TEXT NOT NULL);
        CREATE TABLE orders(id INTEGER PRIMARY KEY, payment_status TEXT);
        CREATE TABLE products(id INTEGER PRIMARY KEY, title TEXT);
        CREATE TABLE discount_rules(
            id INTEGER PRIMARY KEY, campaign_id INTEGER NOT NULL,
            FOREIGN KEY(campaign_id) REFERENCES discount_campaigns(id) ON DELETE CASCADE
        );
        CREATE TABLE discount_rule_targets(
            rule_id INTEGER NOT NULL,
            FOREIGN KEY(rule_id) REFERENCES discount_rules(id) ON DELETE CASCADE
        );
        CREATE TABLE discount_codes(
            id INTEGER PRIMARY KEY, campaign_id INTEGER NOT NULL,
            rule_id INTEGER NOT NULL, code TEXT, normalized_code TEXT,
            FOREIGN KEY(campaign_id) REFERENCES discount_campaigns(id) ON DELETE CASCADE,
            FOREIGN KEY(rule_id) REFERENCES discount_rules(id) ON DELETE CASCADE
        );
        CREATE TABLE cart_discount_codes(user_id INTEGER, code TEXT);
        CREATE TABLE campaign_studio_queue(
            id INTEGER PRIMARY KEY, campaign_id INTEGER NOT NULL,
            FOREIGN KEY(campaign_id) REFERENCES discount_campaigns(id) ON DELETE CASCADE
        );
        CREATE TABLE discount_redemptions(
            id INTEGER PRIMARY KEY, campaign_id INTEGER, code_id INTEGER,
            FOREIGN KEY(code_id) REFERENCES discount_codes(id)
        );
        CREATE TABLE campaign_redemptions(
            id INTEGER PRIMARY KEY, campaign_id INTEGER NOT NULL,
            FOREIGN KEY(campaign_id) REFERENCES discount_campaigns(id)
        );
        CREATE TABLE order_discounts(
            id INTEGER PRIMARY KEY, order_id INTEGER, campaign_id INTEGER,
            title TEXT, amount INTEGER,
            FOREIGN KEY(order_id) REFERENCES orders(id)
        );
        CREATE TABLE campaign_raffles(id INTEGER PRIMARY KEY, campaign_id INTEGER);
        CREATE TABLE campaign_raffle_entries(id INTEGER PRIMARY KEY, raffle_id INTEGER);
        CREATE TABLE campaign_scheduled_posts(id INTEGER PRIMARY KEY, campaign_id INTEGER);
        """)
        self.con.executescript("""
        INSERT INTO discount_campaigns VALUES(7,'کمپین آزمایشی');
        INSERT INTO orders VALUES(50,'approved');
        INSERT INTO products VALUES(9,'محصول سالم');
        INSERT INTO discount_rules VALUES(3,7);
        INSERT INTO discount_rule_targets VALUES(3);
        INSERT INTO discount_codes VALUES(4,7,3,'YALDA15','YALDA15');
        INSERT INTO cart_discount_codes VALUES(99,'YALDA15');
        INSERT INTO campaign_studio_queue VALUES(2,7);
        INSERT INTO discount_redemptions VALUES(1,7,4);
        INSERT INTO campaign_redemptions VALUES(1,7);
        INSERT INTO order_discounts VALUES(1,50,7,'تخفیف یلدا',150000);
        INSERT INTO campaign_raffles VALUES(12,7);
        INSERT INTO campaign_raffle_entries VALUES(20,12);
        INSERT INTO campaign_scheduled_posts VALUES(30,7);
        """)
        self.patch = patch.object(db, "connect")
        self.mock_connect = self.patch.start()
        self.mock_connect.return_value.__enter__.return_value = self.con
        self.mock_connect.return_value.__exit__.return_value = False
        self.addCleanup(self.patch.stop)

    def test_permanent_delete_removes_campaign_data_but_preserves_orders(self):
        result = db.delete_discount_campaign(7)
        self.assertEqual(result["title"], "کمپین آزمایشی")
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM discount_campaigns").fetchone()[0], 0)
        for table in (
            "discount_rules", "discount_rule_targets", "discount_codes",
            "cart_discount_codes", "campaign_studio_queue",
            "discount_redemptions", "campaign_redemptions",
            "campaign_raffles", "campaign_raffle_entries",
            "campaign_scheduled_posts",
        ):
            self.assertEqual(
                self.con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],
                0,
                table,
            )
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 1)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM products").fetchone()[0], 1)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM order_discounts").fetchone()[0], 1)
        historical = db.discount_report()
        self.assertEqual(historical[0]["campaign_id"], 7)
        self.assertEqual(historical[0]["title"], "کمپین حذف‌شده #7")
        self.assertEqual(historical[0]["orders_count"], 1)
        self.assertEqual(historical[0]["discount_amount"], 150000)

    def test_missing_campaign_returns_false(self):
        self.assertFalse(db.delete_discount_campaign(999))


if __name__ == "__main__":
    unittest.main()
