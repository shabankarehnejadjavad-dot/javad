import unittest
from unittest.mock import patch
import sqlite3
import campaign_hub


class CampaignHubTests(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        self.con.executescript("""
        CREATE TABLE discount_campaigns(
            id INTEGER PRIMARY KEY, title TEXT, status TEXT,
            starts_at TEXT, ends_at TEXT, created_at TEXT
        );
        CREATE TABLE campaign_raffles(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            campaign_id INTEGER, title TEXT NOT NULL, prize TEXT NOT NULL,
            conditions TEXT NOT NULL DEFAULT '', closes_at TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open', winner_user_id INTEGER,
            winner_entry_id INTEGER, created_at TEXT NOT NULL, drawn_at TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE campaign_raffle_entries(
            id INTEGER PRIMARY KEY AUTOINCREMENT, raffle_id INTEGER,
            user_id INTEGER, display_name TEXT, created_at TEXT,
            UNIQUE(raffle_id,user_id)
        );
        CREATE TABLE campaign_scheduled_posts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,campaign_id INTEGER,text TEXT,
            image_file_id TEXT,scheduled_at TEXT,status TEXT,attempts INTEGER,
            last_error TEXT,created_at TEXT,published_at TEXT
        );
        """)
        self.connect_patch = patch.object(campaign_hub.db, "connect", return_value=self.con)
        self.connect_patch.start()
        self.addCleanup(self.connect_patch.stop)

    def test_create_raffle_validates_and_persists(self):
        rid = campaign_hub.create_raffle("یلدای گام استایل", "کارت هدیه")
        self.assertEqual(rid, 1)
        self.assertEqual(campaign_hub.list_raffles()[0]["status"], "open")

    def test_duplicate_entry_is_rejected(self):
        rid = campaign_hub.create_raffle("جشنواره", "جایزه")
        self.assertTrue(campaign_hub.register_raffle_entry(rid, 123, "مشتری"))
        self.assertFalse(campaign_hub.register_raffle_entry(rid, 123, "مشتری"))

    def test_draw_persists_single_winner_and_blocks_redraw(self):
        rid = campaign_hub.create_raffle("جشنواره", "جایزه")
        campaign_hub.register_raffle_entry(rid, 123, "الف")
        campaign_hub.register_raffle_entry(rid, 456, "ب")
        winner = campaign_hub.draw_raffle_winner(rid)
        self.assertIn(winner["user_id"], (123, 456))
        with self.assertRaises(ValueError):
            campaign_hub.draw_raffle_winner(rid)

    def test_scheduled_post_claim_and_finish(self):
        pid = campaign_hub.create_scheduled_post(None, "اطلاعیه", "", "2000-01-01T10:00:00+03:30")
        claimed = campaign_hub.claim_due_scheduled_posts()
        self.assertEqual([item["id"] for item in claimed], [pid])
        self.assertEqual(claimed[0]["status"], "sending")
        self.assertTrue(campaign_hub.finish_scheduled_post(pid, True))
        self.assertEqual(campaign_hub.list_scheduled_posts()[0]["status"], "published")
        self.assertFalse(campaign_hub.cancel_scheduled_post(pid))

    def test_raffle_deadline_requires_timezone(self):
        with self.assertRaises(ValueError):
            campaign_hub.create_raffle("جشنواره", "جایزه", closes_at="2026-12-25T20:00:00")


if __name__ == "__main__":
    unittest.main()
