import io
import unittest

from PIL import Image

import campaign_studio


class CampaignStudioPosterTests(unittest.TestCase):
    def test_poster_is_valid_jpeg_with_square_dimensions(self):
        source = io.BytesIO()
        Image.new("RGB", (640, 480), "#D8D8D8").save(source, format="JPEG")
        result = campaign_studio.render_campaign_poster(
            source_image=source.getvalue(),
            campaign_title="جشنواره یلدایی",
            product_title="ساعت کاسیو",
            old_price=2500000,
            new_price=2100000,
            discount_amount=400000,
            discount_percent=16,
            code="YALDA16",
        )
        image = Image.open(io.BytesIO(result))
        self.assertEqual(image.format, "JPEG")
        self.assertEqual(image.size, (1080, 1080))

    def test_invalid_source_image_is_rejected(self):
        with self.assertRaises(ValueError):
            campaign_studio.render_campaign_poster(
                source_image=b"not-an-image",
                campaign_title="کمپین",
                product_title="محصول",
                old_price=1000,
                new_price=900,
                discount_amount=100,
            )


if __name__ == "__main__":
    unittest.main()
