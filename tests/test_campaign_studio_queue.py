import unittest
import tempfile
from pathlib import Path

import db


class CampaignStudioQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_db = db.DB
        db.DB = Path(self.temp.name) / "store.db"
        db.init_db()
        with db.connect() as con:
            con.execute("INSERT INTO discount_campaigns(title,status) VALUES(?,?)", ("جشنواره آزمایشی", "active"))
        self.campaign_id = 1

    def tearDown(self):
        db.DB = self.original_db
        self.temp.cleanup()

    def test_persistent_asset_and_published_lock(self):
        item = {"product_id": 10, "variant_id": 20, "product_title": "ساعت", "new_price": 19278000}
        self.assertTrue(db.save_campaign_studio_asset(self.campaign_id, item, "bale-file-id"))
        saved = db.get_campaign_studio_asset(self.campaign_id, 20)
        self.assertEqual(saved["image_file_id"], "bale-file-id")
        self.assertEqual(saved["item"]["new_price"], 19278000)
        self.assertTrue(db.mark_campaign_studio_asset_published(saved["id"]))
        self.assertFalse(db.save_campaign_studio_asset(self.campaign_id, item, "replacement"))
        self.assertEqual(db.count_campaign_studio_queue(status="published"), 1)

    def test_ready_item_upsert_does_not_duplicate(self):
        item = {"product_id": 10, "variant_id": 20, "product_title": "ساعت"}
        self.assertTrue(db.save_campaign_studio_asset(self.campaign_id, item, "first"))
        self.assertTrue(db.save_campaign_studio_asset(self.campaign_id, item, "second"))
        self.assertEqual(db.count_campaign_studio_queue(), 1)
        self.assertEqual(db.get_campaign_studio_asset(self.campaign_id, 20)["image_file_id"], "second")


if __name__ == "__main__":
    unittest.main()
