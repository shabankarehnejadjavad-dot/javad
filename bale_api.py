import httpx
import json


class BaleAPI:
    def __init__(self, token):
        self.token = str(token or "")
        self.base = f"https://tapi.bale.ai/bot{self.token}"
        self.file_base = f"https://tapi.bale.ai/file/bot{self.token}"
        self.client = httpx.Client(timeout=45)

    def call(self, method, data=None):
        try:
            response = self.client.post(
                f"{self.base}/{method}",
                json=data or {}
            )
            response.raise_for_status()
            result = response.json()
            if not result.get("ok"):
                raise RuntimeError(
                    f"Bale API error in {method}: "
                    f"{result.get('description', 'Unknown error')}"
                )
            return result.get("result")
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Bale API HTTP error: {exc.response.status_code} in {method}"
            ) from None
        except httpx.RequestError:
            raise RuntimeError(f"Network error while calling {method}") from None

    def updates(self, offset=None, timeout=30):
        data = {"timeout": timeout, "limit": 100}
        if offset is not None:
            data["offset"] = offset
        return self.call("getUpdates", data)

    def send(self, chat_id, text, keyboard=None):
        data = {"chat_id": chat_id, "text": text}
        if keyboard:
            data["reply_markup"] = keyboard
        return self.call("sendMessage", data)

    def send_photo(self, chat_id, photo, caption="", keyboard=None):
        if isinstance(photo, (bytes, bytearray)):
            data = {"chat_id": str(chat_id)}
            if caption:
                data["caption"] = str(caption)
            if keyboard:
                data["reply_markup"] = json.dumps(keyboard, ensure_ascii=False)
            try:
                response = self.client.post(
                    f"{self.base}/sendPhoto",
                    data=data,
                    files={"photo": ("campaign-poster.jpg", bytes(photo), "image/jpeg")}
                )
                response.raise_for_status()
                result = response.json()
                if not result.get("ok"):
                    raise RuntimeError(
                        "Bale API error in sendPhoto: "
                        + str(result.get("description", "Unknown error"))
                    )
                return result.get("result")
            except httpx.HTTPStatusError as exc:
                raise RuntimeError(
                    f"Bale API HTTP error: {exc.response.status_code} in sendPhoto"
                ) from None
            except httpx.RequestError:
                raise RuntimeError("Network error while uploading photo") from None

        data = {"chat_id": chat_id, "photo": photo}
        if caption:
            data["caption"] = caption
        if keyboard:
            data["reply_markup"] = keyboard
        return self.call("sendPhoto", data)

    def download_file(self, file_id, max_bytes=20 * 1024 * 1024):
        info = self.call("getFile", {"file_id": str(file_id)})
        file_path = str((info or {}).get("file_path") or "").lstrip("/")
        if not file_path or ".." in file_path.split("/"):
            raise RuntimeError("Bale returned an invalid file path.")
        try:
            response = self.client.get(f"{self.file_base}/{file_path}")
            response.raise_for_status()
            if len(response.content) > int(max_bytes):
                raise RuntimeError("Product image exceeds the download size limit.")
            return response.content
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Bale file download HTTP error: {exc.response.status_code}"
            ) from None
        except httpx.RequestError:
            raise RuntimeError("Network error while downloading product image") from None

    def send_media_group(self, chat_id, media, keyboard=None):
        data = {"chat_id": chat_id, "media": media}
        if keyboard:
            data["reply_markup"] = keyboard
        return self.call("sendMediaGroup", data)

    def answer(self, callback_id, text=""):
        data = {"callback_query_id": callback_id}
        if text:
            data["text"] = text
        return self.call("answerCallbackQuery", data)

    # -------------------------------------------------
    # Bot profile and identity (Bale Bot API)
    # -------------------------------------------------
    def get_me(self):
        return self.call("getMe")

    def get_my_name(self):
        return self.call("getMyName")

    def set_my_name(self, name):
        name = str(name or "").strip()
        if not name:
            raise ValueError("Bot name cannot be empty")
        return self.call("setMyName", {"name": name})

    def get_my_description(self):
        return self.call("getMyDescription")

    def set_my_description(self, description):
        description = str(description or "").strip()
        if not description:
            raise ValueError("Bot description cannot be empty")
        return self.call("setMyDescription", {"description": description})

    def remove_my_profile_photo(self):
        return self.call("removeMyProfilePhoto")

    def send_sticker(self, chat_id, sticker, emoji=None, keyboard=None):
        if not chat_id:
            raise ValueError("chat_id is required")
        sticker = str(sticker or "").strip()
        if not sticker:
            raise ValueError("sticker is required")
        data = {"chat_id": chat_id, "sticker": sticker}
        if emoji:
            data["emoji"] = str(emoji)
        if keyboard:
            data["reply_markup"] = keyboard
        return self.call("sendSticker", data)

    def close(self):
        self.client.close()
