
import time
import logging
import hashlib
import hmac

import config
import db

from bale_api import BaleAPI
from keyboards import (
    main_menu, inline, variants, quantities, cart_menu,
    shipping_menu, admin_order_menu, product_list, admin_home,
    admin_product_menu, admin_variant_menu, admin_confirm
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
log = logging.getLogger("gam_style_bot")

api = BaleAPI(config.BOT_TOKEN)


# ==================================================
# ابزارهای عمومی
# ==================================================

def send(chat, text, keyboard=None):
    if not chat:
        return None
    return api.send(chat, str(text), keyboard)


def money(value):
    try:
        return f"{int(value or 0):,} تومان"
    except (TypeError, ValueError):
        return "۰ تومان"


def get_chat(message):
    return message.get("chat", {}).get("id")


def get_user(message):
    return message.get("from", {}).get("id")


def get_callback_user(callback):
    return callback.get("from", {}).get("id")


def normalize_digits(value):
    """تبدیل ارقام فارسی و عربی به انگلیسی."""
    result = str(value or "")
    translation = str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
        "01234567890123456789"
    )
    return result.translate(translation)


def parse_positive_int(value):
    value = normalize_digits(value).strip()

    if not value.isascii() or not value.isdigit():
        return None

    number = int(value)
    return number if number > 0 else None


def safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def admin_required(user):
    try:
        user_id = int(user or 0)

        return (
            user_id == int(config.ADMIN_ID)
            and db.admin_session_valid(user_id)
        )
    except Exception:
        return False


def state_payload(user):
    result = db.get_state(user)

    if not result:
        return None, {}

    if isinstance(result, dict):
        payload = result.get("payload") or result.get("data") or {}

        if not isinstance(payload, dict):
            payload = {}

        return result.get("state"), payload

    return result, {}


def set_admin_state(user, stage, payload=None):
    db.set_state(user, stage, payload or {})


def clear_state(user):
    db.clear_state(user)


def answer_callback(callback_id, text=""):
    if not callback_id:
        return

    try:
        api.answer(callback_id, text)
    except Exception:
        log.exception("Callback answer failed")


# ==================================================
# اعتبارسنجی هش رمز مدیریت
# ==================================================

def parse_admin_hash(stored_hash):
    """
    قالب مورد انتظار:
    pbkdf2_sha256$600000$salt_hex$digest_hex
    """

    if not isinstance(stored_hash, str):
        raise ValueError("Hash must be text")

    parts = stored_hash.split("$")

    if len(parts) != 4:
        raise ValueError("Invalid hash format")

    algorithm, iterations_text, salt_hex, digest_hex = parts

    if algorithm != "pbkdf2_sha256":
        raise ValueError("Unsupported algorithm")

    if not iterations_text.isascii() or not iterations_text.isdigit():
        raise ValueError("Invalid iteration count")

    iterations = int(iterations_text)

    if not 100000 <= iterations <= 2000000:
        raise ValueError("Iteration count out of range")

    if len(salt_hex) != 32:
        raise ValueError("Invalid salt length")

    if len(digest_hex) != 64:
        raise ValueError("Invalid digest length")

    try:
        salt = bytes.fromhex(salt_hex)
        expected_digest = bytes.fromhex(digest_hex)
    except ValueError:
        raise ValueError("Invalid hexadecimal data")

    if len(salt) != 16 or len(expected_digest) != 32:
        raise ValueError("Invalid salt or digest size")

    return iterations, salt, expected_digest


def verify_admin_hash(pin, stored_hash):
    """
    بررسی PIN با PBKDF2-HMAC-SHA256.
    در صورت نامعتبر بودن قالب هش، ValueError ایجاد می‌شود.
    """

    iterations, salt, expected_digest = parse_admin_hash(stored_hash)

    actual_digest = hashlib.pbkdf2_hmac(
        "sha256",
        pin.encode("utf-8"),
        salt,
        iterations,
        dklen=32
    )

    return hmac.compare_digest(actual_digest, expected_digest)


# ==================================================
# محصولات مشتری
# ==================================================

def show_products(chat):
    products = db.list_products(active_only=True)

    if not products:
        send(chat, "فعلاً محصولی برای نمایش وجود ندارد.", main_menu())
        return

    send(
        chat,
        "🛍 محصولات فروشگاه\n\n"
        "برای مشاهده جزئیات، یک محصول را انتخاب کنید:",
        product_list(products)
    )


def show_product(chat, product_id):
    product = db.get_product(product_id)

    if not product or not product.get("active"):
        send(chat, "این محصول در دسترس نیست.", main_menu())
        return

    options = db.get_variants(product_id, active_only=True)

    if not options:
        send(chat, "در حال حاضر تنوع فعالی برای این محصول وجود ندارد.")
        return

    text = (
        f"🛍 {product['title']}\n\n"
        f"{product.get('description') or 'توضیحی ثبت نشده است.'}\n\n"
        "تنوع موردنظر را انتخاب کنید:"
    )

    send(chat, text, variants(options))


# ==================================================
# سبد خرید
# ==================================================

def show_cart(user, chat):
    items = db.cart(user)

    if not items:
        send(chat, "🧺 سبد خرید شما خالی است.", main_menu())
        return

    total = 0
    lines = ["🧺 سبد خرید شما:\n"]

    for item in items:
        title = item.get("product_title", "محصول")
        variant = item.get("variant_title", "")
        quantity = safe_int(item.get("quantity"))
        line_total = safe_int(item.get("line_total"))

        total += line_total

        lines.append(
            f"• {title} - {variant}\n"
            f"  تعداد: {quantity}\n"
            f"  قیمت: {money(line_total)}\n"
        )

    lines.append(f"\nمبلغ کالاها: {money(total)}")
    send(chat, "\n".join(lines), cart_menu())


def start_checkout(user, chat):
    if not db.cart(user):
        send(chat, "سبد خرید شما خالی است.")
        return

    send(chat, "روش ارسال را انتخاب کنید:", shipping_menu())


# ==================================================
# ثبت سفارش
# ==================================================

def begin_name(user, chat, shipping):
    db.set_state(user, "name", {"shipping": shipping})
    send(chat, "نام و نام خانوادگی گیرنده را وارد کنید:")


def process_customer_state(user, chat, message):
    state, payload = state_payload(user)
    text = (message.get("text") or "").strip()

    if not state:
        return False

    if state == "receipt":
        send(chat, "برای این مرحله باید تصویر رسید پرداخت را ارسال کنید.")
        return True

    if state == "admin_pin":
        if safe_int(user) != safe_int(config.ADMIN_ID):
            clear_state(user)
            send(chat, "شما اجازه دسترسی به مدیریت را ندارید.")
            return True

        verify_pin(user, chat, text)
        return True

    if state.startswith("admin_"):
        if not admin_required(user):
            clear_state(user)
            send(chat, "نشست مدیریت معتبر نیست. دوباره وارد شوید.")
            return True

        return process_admin_state(user, chat, text, state, payload)

    if state == "name":
        if len(text) < 5:
            send(chat, "نام و نام خانوادگی معتبر وارد کنید.")
            return True

        payload["name"] = text
        db.set_state(user, "phone", payload)
        send(chat, "شماره موبایل گیرنده را وارد کنید:")
        return True

    if state == "phone":
        phone = normalize_digits(text)
        phone = phone.replace(" ", "").replace("-", "")

        if (
            len(phone) != 11
            or not phone.isascii()
            or not phone.isdigit()
            or not phone.startswith("09")
        ):
            send(chat, "شماره موبایل باید با 09 شروع شود و ۱۱ رقم باشد.")
            return True

        payload["phone"] = phone
        db.set_state(user, "postal", payload)
        send(chat, "کد پستی ده‌رقمی را وارد کنید:")
        return True

    if state == "postal":
        postal = normalize_digits(text).replace(" ", "")

        if (
            not postal.isascii()
            or not postal.isdigit()
            or len(postal) != 10
        ):
            send(chat, "کد پستی باید ده رقم باشد.")
            return True

        payload["postal_code"] = postal
        db.set_state(user, "address", payload)
        send(chat, "نشانی کامل گیرنده را وارد کنید:")
        return True

    if state == "address":
        if len(text) < 10:
            send(chat, "لطفاً نشانی کامل‌تری وارد کنید.")
            return True

        payload["address"] = text
        items = db.cart(user)

        if not items:
            clear_state(user)
            send(chat, "سبد خرید شما خالی شده است.")
            return True

        total = sum(
            safe_int(item.get("line_total"))
            for item in items
        )

        order_info = {
            "shipping_method": payload.get("shipping", "post"),
            "recipient_name": payload["name"],
            "phone": payload["phone"],
            "postal_code": payload["postal_code"],
            "address": payload["address"],
            "shipping_cost": 0
        }

        try:
            order_id = db.create_order(user, order_info)

        except ValueError as exc:
            log.warning("Order validation failed: %s", exc)
            send(chat, f"ثبت سفارش انجام نشد: {exc}")
            return True

        except Exception:
            log.exception("Order creation failed")
            send(chat, "ثبت سفارش انجام نشد. لطفاً دوباره تلاش کنید.")
            return True

        if not order_id:
            send(chat, "ثبت سفارش ناموفق بود.")
            return True

        clear_state(user)
        db.set_state(user, "receipt", {"order_id": order_id})

        payment_info = db.get_setting("payment_info")

        if not payment_info:
            payment_info = config.PAYMENT_INFO

        send(
            chat,
            f"✅ سفارش شما ثبت شد.\n"
            f"شماره سفارش: {order_id}\n"
            f"مبلغ کالاها: {money(total)}\n\n"
            f"اطلاعات پرداخت:\n{payment_info}\n\n"
            "پس از پرداخت، تصویر رسید را همین‌جا ارسال کنید."
        )
        return True

    return False


# ==================================================
# مدیریت سفارش‌ها
# ==================================================

def admin_orders(chat):
    orders = db.get_admin_orders()

    if not orders:
        send(chat, "هنوز سفارشی ثبت نشده است.", admin_home())
        return

    labels = {
        "unpaid": "در انتظار پرداخت",
        "pending": "در انتظار رسید",
        "review": "در انتظار بررسی",
        "approved": "پرداخت تأیید شده",
        "rejected": "پرداخت رد شده"
    }

    for order in orders:
        payment = order.get("payment_status", "unpaid")

        text = (
            f"🧾 سفارش شماره {order['id']}\n"
            f"مشتری: {order.get('user_id')}\n"
            f"مبلغ: {money(order.get('final_total') or order.get('total'))}\n"
            f"وضعیت پرداخت: {labels.get(payment, payment)}\n"
            f"گیرنده: {order.get('recipient_name') or order.get('receiver_name') or '-'}\n"
            f"تلفن: {order.get('phone') or '-'}"
        )

        if payment == "review":
            send(chat, text, admin_order_menu(order["id"]))
        else:
            send(chat, text)

    send(chat, "پایان فهرست سفارش‌ها.", admin_home())


def approve_order_safely(order_id):
    try:
        return bool(db.approve_order(int(order_id)))
    except Exception:
        log.exception("Approve order failed")
        return False


def reject_order_safely(order_id):
    try:
        return bool(db.reject_order(int(order_id)))
    except Exception:
        log.exception("Reject order failed")
        return False


# ==================================================
# رسید پرداخت
# ==================================================

def process_photo(user, chat, message):
    if not user or not chat:
        return

    state, payload = state_payload(user)

    if state != "receipt":
        send(chat, "در حال حاضر سفارش در انتظار رسید ندارید.")
        return

    order_id = payload.get("order_id")

    if not order_id:
        clear_state(user)
        send(chat, "اطلاعات سفارش ناقص است. با پشتیبانی تماس بگیرید.")
        return

    photos = message.get("photo") or []

    if not photos:
        send(chat, "تصویر رسید معتبر دریافت نشد.")
        return

    order = db.get_order(order_id)

    if not order or safe_int(order.get("user_id")) != safe_int(user):
        clear_state(user)
        send(chat, "سفارش معتبر نیست.")
        return

    if order.get("payment_status") in ("approved", "rejected"):
        clear_state(user)
        send(chat, "وضعیت پرداخت این سفارش قبلاً مشخص شده است.")
        return

    file_id = photos[-1].get("file_id")

    if not file_id:
        send(chat, "دریافت تصویر ناموفق بود. دوباره ارسال کنید.")
        return

    try:
        saved = db.submit_receipt(order_id, user, file_id)

    except Exception:
        log.exception("Receipt save failed")
        send(chat, "ذخیره رسید ناموفق بود. دوباره تلاش کنید.")
        return

    if not saved:
        send(chat, "ثبت رسید انجام نشد. وضعیت سفارش را بررسی کنید.")
        return

    details = (
        f"🧾 رسید پرداخت جدید\n"
        f"شماره سفارش: {order_id}\n"
        f"شناسه مشتری: {user}\n"
        f"مبلغ: {money(order.get('final_total') or order.get('total'))}\n"
        f"گیرنده: {order.get('recipient_name') or order.get('receiver_name') or '-'}\n"
        f"تلفن: {order.get('phone') or '-'}\n"
        f"کد پستی: {order.get('postal_code') or '-'}\n"
        f"نشانی: {order.get('address') or '-'}\n"
        f"روش ارسال: {order.get('shipping_method') or '-'}"
    )

    try:
        send(config.ADMIN_ID, details, admin_order_menu(order_id))
        api.send_photo(config.ADMIN_ID, file_id, "تصویر رسید پرداخت")

    except Exception:
        log.exception("Admin receipt notification failed")

        # رسید ذخیره شده است؛ وضعیت را حفظ می‌کنیم تا مدیر بتواند
        # از پنل سفارش‌ها آن را بررسی کند.
        send(
            chat,
            "رسید در سیستم ثبت شد، اما ارسال اعلان به مدیر ناموفق بود. "
            "لطفاً با پشتیبانی تماس بگیرید.",
            main_menu()
        )
        clear_state(user)
        return

    clear_state(user)
    send(
        chat,
        "✅ رسید شما ثبت شد و برای بررسی به مدیر فروشگاه ارسال شد.",
        main_menu()
    )


# ==================================================
# ورود و امنیت مدیریت
# ==================================================

def begin_admin_login(user, chat):
    if not config.ADMIN_PASSWORD_HASH:
        log.error("ADMIN_PASSWORD_HASH is not configured")
        send(chat, "ورود مدیریت به دلیل تنظیم‌نشدن رمز امکان‌پذیر نیست.")
        return

    security = db.admin_security(user)
    locked_until = safe_int(security.get("locked_until"))

    if locked_until > time.time():
        remaining = int(locked_until - time.time())
        send(
            chat,
            f"ورود موقتاً قفل است. زمان باقی‌مانده: {remaining} ثانیه"
        )
        return

    db.set_state(user, "admin_pin", {})
    send(chat, "رمز شش‌رقمی مدیریت را وارد کنید:")


def verify_pin(user, chat, text):
    if safe_int(user) != safe_int(config.ADMIN_ID):
        clear_state(user)
        send(chat, "شما اجازه دسترسی به مدیریت را ندارید.")
        return

    security = db.admin_security(user)
    locked_until = safe_int(security.get("locked_until"))

    if locked_until > time.time():
        remaining = int(locked_until - time.time())
        send(
            chat,
            f"ورود موقتاً قفل است. زمان باقی‌مانده: {remaining} ثانیه"
        )
        return

    stored_hash = config.ADMIN_PASSWORD_HASH

    if not stored_hash:
        clear_state(user)
        send(chat, "رمز مدیریت در تنظیمات برنامه تعریف نشده است.")
        return

    normalized = normalize_digits(text)

    if (
        len(normalized) != 6
        or not normalized.isascii()
        or not normalized.isdigit()
    ):
        security = db.failed_admin_login(user)

        if security.get("locked"):
            clear_state(user)
            send(chat, "تعداد تلاش ناموفق زیاد است. ورود برای ۲۰ دقیقه قفل شد.")
        else:
            send(
                chat,
                f"رمز باید دقیقاً شش رقم باشد. "
                f"تلاش ناموفق: {security.get('attempts', 0)}/3"
            )
        return

    try:
        valid = verify_admin_hash(normalized, stored_hash)

    except ValueError:
        log.error("ADMIN_PASSWORD_HASH has an invalid format")
        clear_state(user)
        send(
            chat,
            "تنظیمات رمز مدیریت معتبر نیست. "
            "رمز را با ابزار تنظیم رمز مدیریت دوباره تنظیم کنید."
        )
        return

    except Exception:
        log.exception("Admin password verification failed")
        send(chat, "بررسی رمز با خطا مواجه شد. دوباره تلاش کنید.")
        return

    if not valid:
        security = db.failed_admin_login(user)

        if security.get("locked"):
            clear_state(user)
            send(chat, "تلاش‌های ناموفق زیاد شد. ورود برای ۲۰ دقیقه قفل شد.")
        else:
            send(
                chat,
                f"رمز اشتباه است. تلاش ناموفق: "
                f"{security.get('attempts', 0)}/3"
            )
        return

    db.admin_login_ok(user)
    clear_state(user)
    db.admin_log(user, "admin_login", "ورود موفق به مدیریت")

    send(chat, "✅ ورود موفق بود.", admin_home())


# ==================================================
# پنل مدیریت محصولات
# ==================================================

def show_admin_products(chat):
    products = db.list_products(active_only=False)

    if not products:
        send(chat, "محصولی ثبت نشده است.", admin_home())
        return

    rows = []

    for product in products:
        status = "فعال" if product.get("active") else "غیرفعال"

        rows.append([{
            "text": f"{product['title']} | {status}",
            "callback_data": f"admin_product:{product['id']}"
        }])

    rows.append([{
        "text": "بازگشت",
        "callback_data": "admin_home"
    }])

    send(chat, "📦 مدیریت محصولات\nیک محصول را انتخاب کنید:", inline(rows))


def show_admin_product(chat, product_id):
    product = db.get_product(product_id)

    if not product:
        send(chat, "محصول پیدا نشد.")
        return

    status = "فعال" if product.get("active") else "غیرفعال"

    text = (
        f"📦 {product['title']}\n"
        f"وضعیت: {status}\n"
        f"توضیحات: {product.get('description') or '-'}"
    )

    send(
        chat,
        text,
        admin_product_menu(product_id, bool(product.get("active")))
    )


def show_admin_variants(chat, product_id):
    options = db.get_variants(product_id, active_only=False)

    if not options:
        send(chat, "برای این محصول تنوعی ثبت نشده است.")
        return

    rows = []

    for item in options:
        status = "فعال" if item.get("active") else "غیرفعال"

        rows.append([{
            "text": (
                f"{item['title']} | {money(item['price'])} "
                f"| موجودی {item['stock']} | {status}"
            ),
            "callback_data": f"admin_variant:{item['id']}"
        }])

    rows.append([{
        "text": "بازگشت",
        "callback_data": f"admin_product:{product_id}"
    }])

    send(chat, "تنوع موردنظر را انتخاب کنید:", inline(rows))


# ==================================================
# مراحل متنی مدیریت
# ==================================================

def process_admin_state(user, chat, text, state, payload):
    if not admin_required(user):
        clear_state(user)
        send(chat, "نشست مدیریت منقضی شده است.")
        return True

    if state == "admin_add_title":
        if len(text) < 2:
            send(chat, "نام محصول معتبر نیست.")
            return True

        payload["title"] = text
        db.set_state(user, "admin_add_description", payload)
        send(
            chat,
            "توضیحات محصول را وارد کنید. برای بدون توضیح، - بفرستید:"
        )
        return True

    if state == "admin_add_description":
        payload["description"] = "" if text == "-" else text
        db.set_state(user, "admin_add_variant", payload)
        send(chat, "نام تنوع محصول را وارد کنید:")
        return True

    if state == "admin_add_variant":
        if not text:
            send(chat, "نام تنوع را وارد کنید.")
            return True

        payload["variant"] = text
        db.set_state(user, "admin_add_price", payload)
        send(chat, "قیمت را به تومان و فقط به‌صورت عدد وارد کنید:")
        return True

    if state == "admin_add_price":
        price = parse_positive_int(text)

        if price is None:
            send(chat, "قیمت باید عددی مثبت باشد.")
            return True

        payload["price"] = price
        db.set_state(user, "admin_add_stock", payload)
        send(chat, "موجودی اولیه را وارد کنید:")
        return True

    if state == "admin_add_stock":
        stock_text = normalize_digits(text).strip()

        if (
            not stock_text.isascii()
            or not stock_text.isdigit()
        ):
            send(chat, "موجودی باید عدد صحیح و غیرمنفی باشد.")
            return True

        stock = int(stock_text)

        try:
            product_id = db.add_product(
                payload["title"],
                payload["variant"],
                payload["price"],
                stock,
                payload.get("description", "")
            )

        except Exception:
            log.exception("Add product failed")
            send(chat, "ثبت محصول ناموفق بود.")
            return True

        clear_state(user)
        db.admin_log(user, "add_product", f"product_id={product_id}")
        send(chat, "✅ محصول ثبت شد.", admin_home())
        return True

    if state == "admin_payment":
        if not text:
            send(chat, "اطلاعات پرداخت نمی‌تواند خالی باشد.")
            return True

        db.set_setting("payment_info", text)
        clear_state(user)
        db.admin_log(user, "payment_settings", "تغییر اطلاعات پرداخت")
        send(chat, "اطلاعات پرداخت ذخیره شد.", admin_home())
        return True

    if state == "admin_edit_product_title":
        if len(text) < 2:
            send(chat, "نام محصول معتبر نیست.")
            return True

        payload["title"] = text
        db.set_state(user, "admin_edit_product_desc", payload)
        send(
            chat,
            "توضیحات جدید را وارد کنید. برای خالی‌کردن توضیحات، - بفرستید:"
        )
        return True

    if state == "admin_edit_product_desc":
        description = "" if text == "-" else text

        ok = db.update_product(
            payload["product_id"],
            title=payload["title"],
            description=description
        )

        clear_state(user)
        send(
            chat,
            "✅ مشخصات محصول ویرایش شد." if ok else "ویرایش انجام نشد.",
            admin_home()
        )
        return True

    if state in (
        "admin_variant_title",
        "admin_variant_price",
        "admin_variant_stock"
    ):
        variant_id = payload.get("variant_id")
        field = payload.get("field")

        if field == "title":
            if not text:
                send(chat, "نام تنوع خالی است.")
                return True

            value = text

        elif field in ("price", "stock"):
            normalized = normalize_digits(text).strip()

            if (
                not normalized.isascii()
                or not normalized.isdigit()
            ):
                send(chat, "مقدار باید عددی باشد.")
                return True

            value = int(normalized)

            if field == "price" and value <= 0:
                send(chat, "قیمت باید بیشتر از صفر باشد.")
                return True

        else:
            clear_state(user)
            send(chat, "نوع ویرایش نامعتبر است.")
            return True

        try:
            ok = db.update_variant(variant_id, **{field: value})

        except Exception:
            log.exception("Variant update failed")
            send(chat, "ذخیره تغییر ناموفق بود.")
            return True

        clear_state(user)
        send(
            chat,
            "✅ تغییر ذخیره شد." if ok else "ذخیره تغییر ناموفق بود.",
            admin_home()
        )
        return True

    return False


# ==================================================
# پیام‌های متنی
# ==================================================

def process_message(message):
    user = get_user(message)
    chat = get_chat(message)
    text = (message.get("text") or "").strip()

    if not user or not chat:
        return

    if text == "/start":
        state, _ = state_payload(user)

        if state != "receipt":
            clear_state(user)

        send(chat, f"به {config.STORE_TITLE} خوش آمدید.", main_menu())
        return

    if text == "/cancel":
        state, _ = state_payload(user)

        if state == "receipt":
            send(chat, "برای تکمیل سفارش باید رسید را ارسال کنید.")
            return

        clear_state(user)
        send(chat, "عملیات لغو شد.", main_menu())
        return

    if text == "/admin":
        if safe_int(user) != safe_int(config.ADMIN_ID):
            send(chat, "شما اجازه دسترسی به مدیریت را ندارید.")
            return

        if admin_required(user):
            send(chat, "پنل مدیریت:", admin_home())
        else:
            begin_admin_login(user, chat)

        return

    if process_customer_state(user, chat, message):
        return

    if admin_required(user):
        if text == "➕ افزودن محصول":
            db.set_state(user, "admin_add_title", {})
            send(chat, "نام محصول جدید را وارد کنید:")
            return

        if text == "📦 مدیریت محصولات":
            show_admin_products(chat)
            return

        if text == "🧾 سفارش‌ها":
            admin_orders(chat)
            return

        if text == "📊 گزارش فروش":
            report = db.sales_report()

            send(
                chat,
                f"📊 گزارش فروش\n\n"
                f"تعداد سفارش‌ها: {report.get('orders_count', 0)}\n"
                f"مجموع فروش: {money(report.get('sales_total', 0))}",
                admin_home()
            )
            return

        if text == "💳 تنظیمات پرداخت":
            db.set_state(user, "admin_payment", {})
            send(chat, "اطلاعات پرداخت جدید را ارسال کنید:")
            return

        if text == "👥 مشتریان":
            count = db.customers_count()
            send(
                chat,
                f"تعداد مشتریان دارای سفارش: {count}",
                admin_home()
            )
            return

        if text == "🚪 خروج از مدیریت":
            db.admin_logout(user)
            clear_state(user)
            db.admin_log(user, "admin_logout", "خروج از مدیریت")
            send(chat, "از پنل مدیریت خارج شدید.", main_menu())
            return

    if text == "🛍 محصولات":
        show_products(chat)
        return

    if text == "🧺 سبد خرید":
        show_cart(user, chat)
        return

    if text == "📦 سفارش‌های من":
        orders = db.get_user_orders(user)

        if not orders:
            send(chat, "هنوز سفارشی ثبت نکرده‌اید.")
            return

        for order in orders:
            send(
                chat,
                f"سفارش شماره {order['id']}\n"
                f"مبلغ: {money(order.get('final_total') or order.get('total'))}\n"
                f"وضعیت پرداخت: {order.get('payment_status', '-')}"
            )
        return

    if text == "👤 پروفایل":
        send(chat, f"شناسه کاربری شما: {user}")
        return

    if text == "🔎 جستجو":
        send(chat, "قابلیت جستجو هنوز تکمیل نشده است.")
        return

    if text == "⭐ علاقه‌مندی‌ها":
        send(chat, "فهرست علاقه‌مندی‌ها هنوز تکمیل نشده است.")
        return

    if text == "🤝 پشتیبانی":
        send(chat, "برای پشتیبانی با مدیر فروشگاه با آیدی @javad313_P در ارتباط باشید.")
        return

    send(chat, "از منوی زیر استفاده کنید.", main_menu())


# ==================================================
# دکمه‌های شیشه‌ای
# ==================================================

def process_callback(callback):
    user = get_callback_user(callback)
    callback_id = callback.get("id")
    message = callback.get("message") or {}
    chat = get_chat(message)
    data = callback.get("data", "")

    answer_callback(callback_id)

    if not user or not chat:
        return

    if data == "menu":
        send(chat, "منوی اصلی:", main_menu())
        return

    if data == "cancel":
        state, _ = state_payload(user)

        if state == "receipt":
            send(chat, "برای تکمیل سفارش باید ابتدا رسید را ارسال کنید.")
            return

        clear_state(user)
        send(chat, "عملیات لغو شد.", main_menu())
        return

    # --------------------------------------------------
    # محصولات
    # --------------------------------------------------

    if data.startswith("product:"):
        try:
            product_id = int(data.split(":", 1)[1])
            show_product(chat, product_id)
        except (ValueError, IndexError):
            send(chat, "محصول نامعتبر است.")
        return

    if data.startswith("variant:"):
        try:
            variant_id = int(data.split(":", 1)[1])
            item = db.get_variant(variant_id)

            if not item or not item.get("active"):
                send(chat, "این تنوع در دسترس نیست.")
                return

            product = db.get_product(item["product_id"])

            if not product or not product.get("active"):
                send(chat, "این محصول در دسترس نیست.")
                return

            if safe_int(item.get("stock")) <= 0:
                send(chat, "موجودی این تنوع به پایان رسیده است.")
                return

            send(
                chat,
                f"تنوع: {item['title']}\n"
                f"قیمت: {money(item['price'])}\n"
                f"موجودی: {item['stock']}\n\n"
                "تعداد را انتخاب کنید:",
                quantities(variant_id)
            )

        except (ValueError, IndexError):
            send(chat, "تنوع نامعتبر است.")
        return

    if data.startswith("qty:"):
        try:
            _, variant_id, quantity = data.split(":")
            variant_id = int(variant_id)
            quantity = int(quantity)

            if quantity < 1 or quantity > 9:
                send(chat, "تعداد انتخابی نامعتبر است.")
                return

            item = db.get_variant(variant_id)

            if not item or not item.get("active"):
                send(chat, "این تنوع در دسترس نیست.")
                return

            product = db.get_product(item["product_id"])

            if not product or not product.get("active"):
                send(chat, "این محصول در دسترس نیست.")
                return

            if quantity > safe_int(item.get("stock")):
                send(chat, "موجودی کافی نیست.")
                return

            send(
                chat,
                f"تعداد انتخابی: {quantity}\n"
                f"قیمت: {money(item['price'] * quantity)}",
                inline([
                    [{
                        "text": "افزودن به سبد",
                        "callback_data": f"add:{variant_id}:{quantity}"
                    }],
                    [{
                        "text": "بازگشت",
                        "callback_data": f"variant:{variant_id}"
                    }]
                ])
            )

        except (ValueError, IndexError):
            send(chat, "درخواست نامعتبر است.")
        return

    if data.startswith("add:"):
        try:
            _, variant_id, quantity = data.split(":")
            variant_id = int(variant_id)
            quantity = int(quantity)

            if quantity < 1 or quantity > 9:
                send(chat, "تعداد انتخابی نامعتبر است.")
                return

            item = db.get_variant(variant_id)

            if not item or not item.get("active"):
                send(chat, "این تنوع دیگر در دسترس نیست.")
                return

            product = db.get_product(item["product_id"])

            if not product or not product.get("active"):
                send(chat, "این محصول دیگر در دسترس نیست.")
                return

            if quantity > safe_int(item.get("stock")):
                send(chat, "موجودی کافی نیست.")
                return

            db.add_cart(user, variant_id, quantity)
            send(chat, "✅ محصول به سبد خرید اضافه شد.", main_menu())

        except ValueError as exc:
            send(chat, str(exc))

        except Exception:
            log.exception("Add to cart failed")
            send(chat, "افزودن به سبد خرید ناموفق بود.")
        return

    # --------------------------------------------------
    # خرید
    # --------------------------------------------------

    if data == "checkout":
        start_checkout(user, chat)
        return

    if data.startswith("shipping:"):
        shipping = data.split(":", 1)[1]

        if shipping not in ("post", "tipax"):
            send(chat, "روش ارسال نامعتبر است.")
            return

        begin_name(user, chat, shipping)
        return

    if data == "cart_clear":
        db.clear_cart(user)
        send(chat, "سبد خرید خالی شد.", main_menu())
        return

    # --------------------------------------------------
    # پنل مدیریت
    # --------------------------------------------------

    admin_actions = (
        "admin_home",
        "admin_products",
        "admin_product:",
        "admin_variant:",
        "edit_product:",
        "edit_variants:",
        "variant_title:",
        "variant_price:",
        "variant_stock:",
        "toggle_product:",
        "confirm:",
        "approve:",
        "reject:"
    )

    if data.startswith(admin_actions):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست. دوباره وارد شوید.")
            return

    if data == "admin_home":
        send(chat, "پنل مدیریت:", admin_home())
        return

    if data == "admin_products":
        show_admin_products(chat)
        return

    if data.startswith("admin_product:"):
        try:
            show_admin_product(chat, int(data.split(":", 1)[1]))
        except (ValueError, IndexError):
            send(chat, "شناسه محصول نامعتبر است.")
        return

    if data.startswith("edit_product:"):
        try:
            product_id = int(data.split(":", 1)[1])
            product = db.get_product(product_id)

            if not product:
                send(chat, "محصول پیدا نشد.")
                return

            set_admin_state(
                user,
                "admin_edit_product_title",
                {"product_id": product_id}
            )
            send(chat, "نام جدید محصول را وارد کنید:")

        except (ValueError, IndexError):
            send(chat, "شناسه محصول نامعتبر است.")
        return

    if data.startswith("edit_variants:"):
        try:
            show_admin_variants(chat, int(data.split(":", 1)[1]))
        except (ValueError, IndexError):
            send(chat, "شناسه محصول نامعتبر است.")
        return

    if data.startswith("admin_variant:"):
        try:
            variant_id = int(data.split(":", 1)[1])
            item = db.get_variant(variant_id)

            if not item:
                send(chat, "تنوع پیدا نشد.")
                return

            send(
                chat,
                f"تنوع: {item['title']}\n"
                f"قیمت: {money(item['price'])}\n"
                f"موجودی: {item['stock']}",
                admin_variant_menu(variant_id)
            )

        except (ValueError, IndexError):
            send(chat, "شناسه تنوع نامعتبر است.")
        return

    variant_fields = {
        "variant_title": (
            "title",
            "admin_variant_title",
            "نام جدید تنوع را وارد کنید:"
        ),
        "variant_price": (
            "price",
            "admin_variant_price",
            "قیمت جدید را به تومان وارد کنید:"
        ),
        "variant_stock": (
            "stock",
            "admin_variant_stock",
            "موجودی جدید را وارد کنید:"
        )
    }

    for prefix, details in variant_fields.items():
        if data.startswith(prefix + ":"):
            try:
                variant_id = int(data.split(":", 1)[1])
                field, state, prompt = details

                if not db.get_variant(variant_id):
                    send(chat, "تنوع پیدا نشد.")
                    return

                set_admin_state(
                    user,
                    state,
                    {
                        "variant_id": variant_id,
                        "field": field
                    }
                )
                send(chat, prompt)

            except (ValueError, IndexError):
                send(chat, "شناسه تنوع نامعتبر است.")
            return

    if data.startswith("toggle_product:"):
        try:
            product_id = int(data.split(":", 1)[1])

            if not db.get_product(product_id):
                send(chat, "محصول پیدا نشد.")
                return

            send(
                chat,
                "از تغییر وضعیت این محصول مطمئن هستید؟",
                admin_confirm("toggle_product", product_id)
            )

        except (ValueError, IndexError):
            send(chat, "شناسه محصول نامعتبر است.")
        return

    if data.startswith("confirm:"):
        try:
            _, action, item_id = data.split(":")
            item_id = int(item_id)

            if action == "toggle_product":
                result = db.toggle_product(item_id)

                if result:
                    db.admin_log(
                        user,
                        "toggle_product",
                        f"product_id={item_id}"
                    )
                    send(chat, "وضعیت محصول تغییر کرد.")
                    show_admin_product(chat, item_id)
                else:
                    send(chat, "تغییر وضعیت انجام نشد.")
            else:
                send(chat, "عملیات تأیید نامعتبر است.")

        except (ValueError, IndexError):
            send(chat, "درخواست نامعتبر است.")

        except Exception:
            log.exception("Confirmation action failed")
            send(chat, "اجرای عملیات ناموفق بود.")
        return

    if data.startswith("approve:"):
        try:
            order_id = int(data.split(":", 1)[1])
            order = db.get_order(order_id)

            if not order:
                send(chat, "سفارش پیدا نشد.")
                return

            success = approve_order_safely(order_id)

            if success:
                db.admin_log(
                    user,
                    "approve_order",
                    f"order_id={order_id}"
                )

                try:
                    send(
                        order["user_id"],
                        f"✅ پرداخت سفارش شماره {order_id} تأیید شد."
                    )
                except Exception:
                    log.exception("Customer approval notification failed")

                send(chat, "پرداخت تأیید شد.")
            else:
                send(chat, "این سفارش قابل تأیید نیست.")

        except Exception:
            log.exception("Approve order failed")
            send(chat, "تأیید سفارش انجام نشد.")
        return

    if data.startswith("reject:"):
        try:
            order_id = int(data.split(":", 1)[1])
            order = db.get_order(order_id)

            if not order:
                send(chat, "سفارش پیدا نشد.")
                return

            success = reject_order_safely(order_id)

            if success:
                db.admin_log(
                    user,
                    "reject_order",
                    f"order_id={order_id}"
                )

                try:
                    send(
                        order["user_id"],
                        f"پرداخت سفارش شماره {order_id} رد شد. "
                        "برای پیگیری با پشتیبانی تماس بگیرید."
                    )
                except Exception:
                    log.exception("Customer rejection notification failed")

                send(chat, "سفارش رد شد و موجودی اقلام برگشت داده شد.")
            else:
                send(chat, "این سفارش قابل رد کردن نیست.")

        except Exception:
            log.exception("Reject order failed")
            send(chat, "رد سفارش انجام نشد.")
        return


# ==================================================
# دریافت به‌روزرسانی‌ها
# ==================================================

def handle_update(update):
    update_id = update.get("update_id")

    if update_id is None:
        return

    with db.connect() as con:
        exists = con.execute(
            "SELECT 1 FROM processed_updates WHERE update_id = ?",
            (update_id,)
        ).fetchone()

    if exists:
        return

    message = update.get("message")

    if message:
        if message.get("photo"):
            process_photo(
                get_user(message),
                get_chat(message),
                message
            )
        else:
            process_message(message)

    callback = update.get("callback_query")

    if callback:
        process_callback(callback)

    with db.connect() as con:
        con.execute(
            """
            INSERT OR IGNORE INTO processed_updates (update_id)
            VALUES (?)
            """,
            (update_id,)
        )


# ==================================================
# اجرای ربات
# ==================================================

def main():
    db.init_db()
    log.info("Bot started")

    offset = None

    try:
        while True:
            try:
                updates = api.updates(
                    offset=offset,
                    timeout=config.POLLING_TIMEOUT
                ) or []

                for update in updates:
                    try:
                        handle_update(update)
                        offset = update["update_id"] + 1

                    except Exception:
                        log.exception(
                            "Update processing failed: update_id=%s",
                            update.get("update_id")
                        )

            except KeyboardInterrupt:
                break

            except Exception:
                log.exception("Polling error")
                time.sleep(3)

    finally:
        api.close()
        log.info("Bot stopped")


if __name__ == "__main__":
    main()

