
import getpass
import hashlib
import secrets
import os
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
ENV_FILE = PROJECT_DIR / ".env"
ITERATIONS = 600_000


def normalize_digits(value):
    translation = str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
        "01234567890123456789"
    )
    return value.translate(translation)


def main():
    if not ENV_FILE.is_file():
        raise SystemExit(
            "فایل .env در پوشه پروژه پیدا نشد."
        )

    pin = normalize_digits(
        getpass.getpass("PIN شش‌رقمی مدیریت: ")
    )
    confirm = normalize_digits(
        getpass.getpass("تکرار PIN: ")
    )

    if len(pin) != 6 or not pin.isascii() or not pin.isdigit():
        raise SystemExit("PIN باید دقیقاً ۶ رقم باشد.")

    if pin != confirm:
        raise SystemExit("PINها یکسان نیستند.")

    salt = secrets.token_bytes(16)

    digest = hashlib.pbkdf2_hmac(
        "sha256",
        pin.encode("utf-8"),
        salt,
        ITERATIONS
    ).hex()

    value = (
        f"pbkdf2_sha256${ITERATIONS}$"
        f"{salt.hex()}${digest}"
    )

    try:
        lines = ENV_FILE.read_text(
            encoding="utf-8-sig"
        ).splitlines()

        lines = [
            line for line in lines
            if not line.strip().startswith(
                "ADMIN_PASSWORD_HASH="
            )
        ]

        lines.append("ADMIN_PASSWORD_HASH=" + value)

        content = "\n".join(lines) + "\n"
        temp_file = ENV_FILE.with_name(".env.tmp")

        temp_file.write_text(
            content,
            encoding="utf-8"
        )

        os.replace(temp_file, ENV_FILE)

    except OSError:
        raise SystemExit(
            "ذخیره تنظیمات انجام نشد. دسترسی فایل را بررسی کنید."
        )

    print("هش PIN مدیریت با موفقیت ذخیره شد.")


if __name__ == "__main__":
    main()
