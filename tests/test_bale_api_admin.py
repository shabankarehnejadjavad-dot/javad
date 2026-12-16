import unittest
from unittest.mock import Mock

from bale_api import BaleAPI


class BaleProfileApiTests(unittest.TestCase):
    def setUp(self):
        self.api = BaleAPI.__new__(BaleAPI)
        self.api.call = Mock(return_value={"ok": True})

    def test_get_me_uses_get_me_method(self):
        self.api.get_me()
        self.api.call.assert_called_once_with("getMe")

    def test_set_my_name_sends_name(self):
        self.api.set_my_name("Gam Style")
        self.api.call.assert_called_once_with(
            "setMyName", {"name": "Gam Style"}
        )

    def test_set_my_description_sends_description(self):
        self.api.set_my_description("Store bot")
        self.api.call.assert_called_once_with(
            "setMyDescription", {"description": "Store bot"}
        )

    def test_empty_name_is_rejected_before_request(self):
        with self.assertRaises(ValueError):
            self.api.set_my_name("  ")
        self.api.call.assert_not_called()

    def test_send_sticker_payload(self):
        self.api.send_sticker(123, "file-id", emoji="🎉")
        self.api.call.assert_called_once_with(
            "sendSticker",
            {"chat_id": 123, "sticker": "file-id", "emoji": "🎉"}
        )

    def test_remove_profile_photo(self):
        self.api.remove_my_profile_photo()
        self.api.call.assert_called_once_with("removeMyProfilePhoto")


if __name__ == "__main__":
    unittest.main(verbosity=2)
