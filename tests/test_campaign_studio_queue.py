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

    def test_full_queue_reset_removes_ready_and_published_records(self):
        item1 = {"product_id": 10, "variant_id": 20, "product_title": "ساعت"}
        item2 = {"product_id": 11, "variant_id": 21, "product_title": "کاپشن"}
        db.save_campaign_studio_asset(self.campaign_id, item1, "ready-image")
        db.save_campaign_studio_asset(self.campaign_id, item2, "published-image")
        published = db.get_campaign_studio_asset(self.campaign_id, 21)
        db.mark_campaign_studio_asset_published(published["id"])
        counts = db.reset_campaign_studio_queue()
        self.assertEqual(counts, {"ready": 1, "published": 1, "total": 2})
        self.assertEqual(db.count_campaign_studio_queue(), 0)
        self.assertEqual(db.reset_campaign_studio_queue(), {"ready": 0, "published": 0, "total": 0})

    def test_custom_caption_persists_and_only_updates_ready_items(self):
        item = {"product_id": 10, "variant_id": 20, "product_title": "ساعت"}
        db.save_campaign_studio_asset(self.campaign_id, item, "image-id")
        saved = db.get_campaign_studio_asset(self.campaign_id, 20)
        self.assertTrue(db.set_campaign_studio_caption(saved["id"], "کپشن اختصاصی محصول"))
        loaded = db.get_campaign_studio_queue_item(saved["id"], ready_only=True)
        self.assertEqual(loaded["custom_caption"], "کپشن اختصاصی محصول")
        self.assertTrue(db.mark_campaign_studio_asset_published(saved["id"]))
        self.assertFalse(db.set_campaign_studio_caption(saved["id"], "ویرایش بعد از انتشار"))

    def test_custom_caption_length_is_limited(self):
        item = {"product_id": 10, "variant_id": 20, "product_title": "ساعت"}
        db.save_campaign_studio_asset(self.campaign_id, item, "image-id")
        saved = db.get_campaign_studio_asset(self.campaign_id, 20)
        with self.assertRaises(ValueError):
            db.set_campaign_studio_caption(saved["id"], "x" * 1001)


if __name__ == "__main__":
    unittest.main()
