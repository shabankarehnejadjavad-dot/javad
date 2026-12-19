import unittest

import campaign_studio


class CampaignStudioDiagnosticsTests(unittest.TestCase):
    def test_empty_campaign_diagnostics_explain_unknown_profit_and_profit_floor(self):
        message = campaign_studio.format_empty_campaign_diagnostics({
            "diagnostics": {
                "unknown_cost": 2,
                "profit_floor": 1,
                "missing_images": 3,
                "no_stock": 0,
            },
            "non_product_rules": [],
        })
        self.assertIn("سود نامشخص", message)
        self.assertIn("کف سود", message)
        self.assertIn(": 1", message)
        self.assertIn("سود قابل تضمین نیست", message)

    def test_asset_status_labels_are_simple_and_consistent(self):
        self.assertEqual(campaign_studio.asset_status_label(None), "بدون تصویر")
        self.assertEqual(
            campaign_studio.asset_status_label({"status": "ready", "image_file_id": "file"}),
            "آماده انتشار",
        )
        self.assertEqual(
            campaign_studio.asset_status_label({"status": "published", "image_file_id": "file"}),
            "منتشرشده",
        )

    def test_empty_campaign_diagnostics_explain_non_product_rules(self):
        message = campaign_studio.format_empty_campaign_diagnostics({
            "diagnostics": {},
            "non_product_rules": ["cart", "shipping"],
        })
        self.assertIn("قانون سبد خرید یا ارسال", message)


if __name__ == "__main__":
    unittest.main()
