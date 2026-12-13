
import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BALE_BOT_TOKEN", "").strip()

try:
    ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
except (TypeError, ValueError):
    ADMIN_ID = 0

STORE_TITLE = os.getenv(
    "STORE_TITLE",
    "فروشگاه گام استایل"
).strip()

POLLING_TIMEOUT = int(
    os.getenv("POLLING_TIMEOUT", "30")
)

PAYMENT_INFO = os.getenv(
    "PAYMENT_INFO",
    "برای دریافت اطلاعات پرداخت با مدیر فروشگاه هماهنگ کنید."
).strip()

# هش PIN مدیریت، نه خود PIN
ADMIN_PASSWORD_HASH = os.getenv(
    "ADMIN_PASSWORD_HASH",
    ""
).strip()

if not BOT_TOKEN:
    raise RuntimeError(
        "توکن ربات در فایل .env تنظیم نشده است."
    )

if ADMIN_ID <= 0:
    raise RuntimeError(
        "شناسه عددی مدیر در فایل .env معتبر نیست."
    )

if POLLING_TIMEOUT < 1 or POLLING_TIMEOUT > 50:
    raise RuntimeError(
        "مقدار POLLING_TIMEOUT باید بین 1 تا 50 باشد."
    )
CHANNEL_ID = "@gam_style"
BOT_USERNAME = "gam_stylebot"