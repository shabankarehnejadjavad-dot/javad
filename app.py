import time
import logging
import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone

import config
import db
import campaign_studio
import campaign_hub

from bale_api import BaleAPI
from keyboards import (
    main_menu, inline, variants, quantities, cart_menu,
    shipping_menu, admin_order_menu, product_list,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

log = logging.getLogger("gam_style_bot")

api = BaleAPI(config.BOT_TOKEN)
def bot_is_enabled():
    with db.connect() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS bot_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        row = con.execute(
            "SELECT value FROM bot_settings WHERE key = ?",
            ("enabled",)
        ).fetchone()

    return row is None or str(row[0]) == "1"


def set_bot_enabled(enabled):
    with db.connect() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS bot_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        con.execute("""
            INSERT OR REPLACE INTO bot_settings (key, value)
            VALUES (?, ?)
        """, ("enabled", "1" if enabled else "0"))

# ==================================================
# پنل مدیریت
# ==================================================

def admin_home():
    """Compact top-level navigation; detailed actions live in section menus."""
    return {
        "keyboard": [
            [{"text": "📦 کالاها"}, {"text": "🧾 فروش و سفارش‌ها"}],
            [{"text": "🎯 بازاریابی و جشنواره"}, {"text": "⚙️ تنظیمات فروشگاه"}],
            [{"text": "📣 مدیریت کانال"}],
            [{"text": "📘 راهنما"}],
            [{"text": "🚪 خروج از مدیریت"}]
        ],
        "resize_keyboard": True
    }


def _show_admin_section(chat, title, description, rows):
    rows = list(rows)
    rows.append([{"text": "🏠 پنل مدیریت", "callback_data": "admin_home"}])
    send(chat, f"{title}\n\n{description}", inline(rows))


def show_admin_products_menu(chat):
    _show_admin_section(chat, "📦 کالاها",
        "ثبت، ویرایش و کنترل موجودی محصولات از این بخش انجام می‌شود.",
        [
            [{"text": "➕ افزودن محصول", "callback_data": "admin_action:add_product"}],
            [{"text": "📥 ثبت محصول با کپشن", "callback_data": "admin_action:product_intake"}],
            [{"text": "📋 مدیریت محصولات", "callback_data": "admin_action:products"}],
            [{"text": "📭 تنوع‌های ناموجود", "callback_data": "admin_action:out_stock"}],
            [{"text": "💰 تنوع‌های بدون قیمت خرید", "callback_data": "admin_action:missing_cost"}],
            [{"text": "📊 ورود گروهی قیمت خرید", "callback_data": "admin_action:cost_import"}],
        ])


def show_admin_sales_menu(chat):
    _show_admin_section(chat, "🧾 فروش و سفارش‌ها",
        "پیگیری سفارش‌ها و مشاهده وضعیت فروش و مشتریان.",
        [
            [{"text": "🧾 مدیریت سفارش‌ها", "callback_data": "admin_action:orders"}],
            [{"text": "📊 گزارش فروش", "callback_data": "admin_action:sales_report"}],
            [{"text": "👥 مشتریان", "callback_data": "admin_action:customers"}],
        ])


def show_admin_marketing_menu(chat):
    _show_admin_section(chat, "🎯 بازاریابی و محتوا",
        "مدیریت تخفیف‌ها، محتوای تبلیغاتی و ارتباط با مشتریان.",
        [
            [{"text": "🏷 مدیریت تخفیف‌ها", "callback_data": "admin_action:discounts"}],
            [{"text": "🎁 مدیریت قرعه‌کشی‌ها", "callback_data": "campaign_hub_home"}],
            [{"text": "🎨 استودیو محتوا و انتشار", "callback_data": "admin_action:studio"}],
            [{"text": "📈 گزارش تخفیف‌ها", "callback_data": "admin_action:discount_report"}],
            [{"text": "📢 ارسال پیام عمومی", "callback_data": "admin_action:broadcast"}],
        ])



def show_admin_channel_menu(chat):
    rows = [
        [{"text": "📋 اطلاعات کانال", "callback_data": "channel_info"}],
        [{"text": "👥 تعداد اعضا و مدیران", "callback_data": "channel_members"}],
        [{"text": "✏️ تغییر نام کانال", "callback_data": "channel_title"}],
        [{"text": "📝 تغییر توضیحات کانال", "callback_data": "channel_description"}],
        [{"text": "📌 سنجاق پیام با شناسه", "callback_data": "channel_pin"}],
        [{"text": "✏️ ویرایش پیام با شناسه", "callback_data": "channel_edit"}],
        [{"text": "🗑 حذف پیام با شناسه", "callback_data": "channel_delete"}],
        [{"text": "🎨 انتشار محتوا", "callback_data": "admin_action:studio"}],
        [{"text": "🗓 زمان‌بندی پیام", "callback_data": "campaign_hub_post_new"}],
        [{"text": "🏠 پنل مدیریت", "callback_data": "admin_home"}],
    ]
    send(chat, "📣 مدیریت کانال گام استایل\n\nاین بخش فقط عملیات مجاز API بله را اجرا می‌کند. دسترسی ربات در کانال باید متناسب با هر عملیات فعال باشد.", inline(rows))


def show_admin_channel_info(chat):
    try:
        info = api.get_chat(config.CHANNEL_ID) or {}
        title = info.get("title") or "-"
        username = info.get("username") or "-"
        chat_type = info.get("type") or "-"
        invite_link = info.get("invite_link") or "در پاسخ API موجود نیست"
        count = api.get_chat_members_count(config.CHANNEL_ID)
        try:
            me = api.get_me() or {}
            bot_member = api.get_chat_member(config.CHANNEL_ID, me.get("id")) or {}
            rights = [
                ("ارسال پست", "can_post_messages"),
                ("ویرایش پیام‌ها", "can_edit_messages"),
                ("حذف پیام‌ها", "can_delete_messages"),
                ("تغییر مشخصات", "can_change_info"),
                ("دعوت اعضا", "can_invite_users"),
            ]
            rights_text = "\\n".join(
                f"{'✅' if bot_member.get(key) else '❌'} {label}"
                for label, key in rights
            )
        except Exception:
            log.exception("Could not inspect channel bot permissions")
            rights_text = "دسترسی‌ها از API قابل دریافت نبودند."
        pinned = info.get("pinned_message") or {}
        pinned_id = pinned.get("message_id") or pinned.get("id") or "ندارد"
        send(chat,
             "📋 اطلاعات کانال\n\n"
             f"نام: {title}\n"
             f"شناسه تنظیم‌شده: {config.CHANNEL_ID}\n"
             f"نام کاربری: @{username if username != '-' else '-'}\n"
             f"نوع: {chat_type}\n"
             f"تعداد اعضا: {count}\n"
             f"پیام سنجاق‌شده: {pinned_id}\n"
             f"لینک دعوت: {invite_link}\\n\\n"
              f"دسترسی‌های ربات:\\n{rights_text}",
             inline([[{"text": "🔄 تازه‌سازی", "callback_data": "channel_info"}],
                     [{"text": "🔙 مدیریت کانال", "callback_data": "channel_menu"}]]))
    except Exception as exc:
        log.exception("Channel info lookup failed")
        send(chat, f"❌ دریافت اطلاعات کانال ناموفق بود.\n{str(exc)[:220]}",
             inline([[{"text": "🔙 مدیریت کانال", "callback_data": "channel_menu"}]]))


def show_admin_channel_members(chat):
    try:
        count = api.get_chat_members_count(config.CHANNEL_ID)
        admins = api.get_chat_administrators(config.CHANNEL_ID) or []
        lines = [f"👥 تعداد اعضای کانال: {count}", "", "مدیران کانال:"]
        for member in admins[:25]:
            person = member.get("user") or {}
            name = " ".join(x for x in [person.get("first_name"), person.get("last_name")] if x) or "بدون نام"
            username = person.get("username")
            status = member.get("status") or "administrator"
            lines.append(f"• {name}" + (f" (@{username})" if username else "") + f" | {status}")
        if not admins:
            lines.append("فهرست مدیران از API دریافت نشد.")
        send(chat, "\n".join(lines),
             inline([[{"text": "🔄 تازه‌سازی", "callback_data": "channel_members"}],
                     [{"text": "🔙 مدیریت کانال", "callback_data": "channel_menu"}]]))
    except Exception as exc:
        log.exception("Channel members lookup failed")
        send(chat, f"❌ دریافت اعضا و مدیران ناموفق بود.\n{str(exc)[:220]}",
             inline([[{"text": "🔙 مدیریت کانال", "callback_data": "channel_menu"}]]))


def show_admin_settings_menu(chat):
    bot_label = "🔴 خاموش کردن ربات" if bot_is_enabled() else "🟢 روشن کردن ربات"
    _show_admin_section(chat, "⚙️ تنظیمات فروشگاه",
        "تنظیمات پرداخت، ارسال، سود و مشخصات ربات.",
        [
            [{"text": "💳 تنظیمات پرداخت", "callback_data": "admin_action:payment"}],
            [{"text": "🚚 تنظیمات ارسال", "callback_data": "admin_action:shipping"}],
            [{"text": "🛡 تنظیمات کف سود", "callback_data": "admin_action:profit"}],
            [{"text": "🤖 هویت ربات", "callback_data": "admin_action:identity"}],
            [{"text": bot_label, "callback_data": "admin_action:toggle_bot"}],
        ])




def show_admin_comprehensive_guide(chat, page=0):
    pages = [
        (
            "📘 راهنمای جامع پنل مدیریت | ۱ از ۷\n\n"
            "🏠 آشنایی با پنل\n"
            "این پنل فقط برای مدیر دارای نشست معتبر باز می‌شود. دکمه‌های صفحه اصلی هرکدام یک بخش عملیاتی را باز می‌کنند. "
            "برای برگشت از بخش‌ها، از دکمه بازگشت همان بخش یا گزینه پنل مدیریت استفاده کن.\n\n"
            "🔐 ورود و امنیت\n"
            "از گزینه «ورود مدیریت» یا دستور /admin وارد شو و رمز مدیریت را ثبت کن. "
            "پس از ورود موفق، نشست مدیریتی معتبر می‌شود. با «خروج از مدیریت» نشست را ببند. "
            "اگر نشست منقضی شد، دوباره وارد شو.\n\n"
            "این راهنما امکانات موجود پنل را توضیح می‌دهد؛ گزینه‌هایی که هنوز تکمیل نشده‌اند جداگانه مشخص شده‌اند."
        ),
        (
            "📘 راهنمای جامع پنل مدیریت | ۲ از ۷\n\n"
            "📦 محصولات\n"
            "«افزودن محصول»: ثبت محصول به‌صورت مرحله‌ای با نام، دسته‌بندی، توضیحات، تصویر و اطلاعات تنوع.\n"
            "«ثبت محصول با کپشن»: ارسال تصویر و کپشن محصول؛ ربات اطلاعات قابل‌تشخیص را استخراج می‌کند، پیش‌نمایش می‌دهد و فقط پس از تأیید ذخیره می‌کند.\n"
            "«مدیریت محصولات»: انتخاب محصول برای مشاهده جزئیات و ویرایش.\n\n"
            "در صفحه محصول می‌توانی مشخصات و ویژگی‌ها را ویرایش کنی، تنوع‌ها را مدیریت کنی، کف سود اختصاصی تعیین کنی، محصول را فعال یا غیرفعال کنی و آن را برای انتشار در کانال بفرستی.\n\n"
            "📌 محصول غیرفعال برای فروش عادی در دسترس مشتری نیست. پیش از انتشار، وضعیت، تصویر، قیمت و موجودی را بررسی کن."
        ),
        (
            "📘 راهنمای جامع پنل مدیریت | ۳ از ۷\n\n"
            "🧩 تنوع، قیمت و موجودی\n"
            "هر محصول می‌تواند چند تنوع داشته باشد؛ مانند رنگ یا سایز. از «مدیریت قیمت و موجودی» وارد فهرست تنوع‌ها شو. "
            "در هر تنوع، نام، ویژگی‌ها، قیمت فروش و موجودی قابل ویرایش است.\n\n"
            "💰 قیمت خرید و کف سود\n"
            "قیمت خرید برای محاسبه تخفیف اجباری نیست؛ تخفیف از قیمت فروش محاسبه می‌شود. اگر قیمت خرید ثبت شده باشد، سیستم کف سود را نیز رعایت می‌کند. "
            "«ورود قیمت خرید از اکسل» برای ثبت گروهی و محاسبه دقیق‌تر سود است: هر ردیف شامل شناسه تنوع و قیمت خرید، جداشده با Tab است.\n"
            "«تنظیمات کف سود» حداقل سود مبلغی و حاشیه سود فروشگاه را تعیین می‌کند؛ کف سود اختصاصی محصول نیز از صفحه همان محصول تنظیم می‌شود. "
            "برای تنوع بدون قیمت خرید، تخفیف قابل اعمال است اما سود قابل تضمین نیست."
        ),
        (
            "📘 راهنمای جامع پنل مدیریت | ۴ از ۷\n\n"
            "🏷 تخفیف‌ها و کمپین‌ها\n"
            "از «مدیریت تخفیف‌ها» وارد بخش تخفیف شو.\n"
            "«ساخت تخفیف ساده» برای تخفیف درصدی یا مبلغ ثابت روی همه محصولات، محصول مشخص، دسته، سبد یا ارسال است. "
            "«ساخت تخفیف پیشرفته» برای تنظیم قانون‌ها، کد، محدودیت‌ها و شرایط دقیق‌تر است.\n"
            "«مدیریت تخفیف‌های ثبت‌شده» برای مشاهده وضعیت، ویرایش فیلدهای مجاز، توقف/فعال‌سازی، بایگانی و بازگردانی است. "
            "«تنظیمات کف سود» و «گزارش عملکرد» ابزارهای کنترل و ارزیابی‌اند.\n"
            "«استودیو محتوای کمپین» برای آماده‌سازی تصویر تبلیغاتی محصولات مشمول و انتشار پس از تأیید مدیر است.\n\n"
            "نکته: فعال بودن کمپین به معنی اعمال تخفیف روی همه سفارش‌ها نیست؛ بازه زمانی، موجودی، کد و شروط قانون بررسی می‌شوند."
        ),
        (
            "📘 راهنمای جامع پنل مدیریت | ۵ از ۷\n\n"
            "🚚 ارسال و پرداخت\n"
            "«تنظیمات ارسال» برای مشاهده و تغییر هزینه روش‌های ارسال پشتیبانی‌شده مانند پست و تیپاکس است. "
            "هزینه درست را پیش از شروع فروش یا تغییر تعرفه ثبت کن.\n"
            "«تنظیمات پرداخت» متن یا اطلاعات پرداختی را که به مشتری نمایش داده می‌شود تغییر می‌دهد. "
            "پس از تغییر، متن را از دید مشتری بررسی کن تا شماره‌ها و توضیحات ناقص نباشند.\n\n"
            "🧾 سفارش‌ها\n"
            "از «سفارش‌ها» سفارش‌های ثبت‌شده را بررسی کن. برای سفارش دارای رسید، اطلاعات سفارش و رسید را کنترل کن؛ "
            "سپس فقط در صورت اطمینان از پرداخت، «تأیید پرداخت» را بزن. در صورت نامعتبر بودن پرداخت، آن را رد کن. "
            "تأیید یا رد اشتباه می‌تواند وضعیت سفارش مشتری را تغییر دهد."
        ),
        (
            "📘 راهنمای جامع پنل مدیریت | ۶ از ۷\n\n"
            "📢 ارتباط با مشتریان و گزارش‌ها\n"
            "«انتشار پیام عمومی» پیام را برای کاربران ثبت‌شده‌ای می‌فرستد که ربات را شروع کرده‌اند و ارسال به آن‌ها امکان‌پذیر است؛ "
            "پیش‌نمایش را با دقت بررسی کن و از ارسال پیام تکراری یا نادرست خودداری کن.\n"
            "«مشتریان» در نسخه فعلی تعداد مشتریان دارای سفارش را نمایش می‌دهد؛ این گزینه هنوز دفترچه کامل مدیریت مشتری نیست.\n"
            "«گزارش فروش» تعداد سفارش‌ها و مجموع فروش ثبت‌شده را نشان می‌دهد. "
            "«گزارش عملکرد تخفیف‌ها» برای بررسی نتیجه کمپین‌ها و تخفیف‌هاست.\n\n"
            "گزارش‌ها ابزار پایش‌اند؛ برای تصمیم مالی، جزئیات سفارش‌ها و قیمت خرید ثبت‌شده را نیز بررسی کن."
        ),
        (
            "📘 راهنمای جامع پنل مدیریت | ۷ از ۷\n\n"
            "🤖 تنظیمات ربات و چک‌لیست روزانه\n"
            "«تنظیمات هویت ربات» برای مشاهده اطلاعات ربات، تغییر نام و توضیحات و حذف تصویر پروفایل است. "
            "«خاموش کردن ربات» و «روشن کردن ربات» دریافت و پاسخ‌گویی عادی ربات را کنترل می‌کند؛ هنگام خاموشی، مشتریان نمی‌توانند مثل حالت عادی خرید را ادامه دهند.\n\n"
            "✅ پیش از انتشار محصول: عنوان، دسته، تصویر، تنوع، قیمت و موجودی را کنترل کن.\n"
            "✅ پیش از فعال‌سازی تخفیف: قیمت خرید و کف سود را بررسی کن.\n"
            "✅ پیش از تأیید پرداخت: رسید و مبلغ سفارش را تطبیق بده.\n"
            "✅ پیش از پیام عمومی: متن و مخاطبان احتمالی را بازبینی کن.\n"
            "✅ پس از پایان کار: از پنل خارج شو.\n\n"
            "برای برگشت به صفحه اصلی، دکمه «پنل مدیریت» را بزن."
        )
    ]
    page = max(0, min(int(page or 0), len(pages) - 1))
    rows = []
    nav = []
    if page > 0:
        nav.append({"text": "⬅️ صفحه قبل", "callback_data": f"admin_guide:{page - 1}"})
    if page < len(pages) - 1:
        nav.append({"text": "صفحه بعد ➡️", "callback_data": f"admin_guide:{page + 1}"})
    if nav:
        rows.append(nav)
    rows.append([{"text": "🏠 بازگشت به پنل مدیریت", "callback_data": "admin_home"}])
    send(chat, pages[page], inline(rows))


def bot_identity_menu():
    return inline([
        [{"text": "📋 مشاهده اطلاعات ربات", "callback_data": "bot_identity_info"}],
        [{"text": "✏️ تغییر نام ربات", "callback_data": "bot_identity_name"}],
        [{"text": "📝 تغییر توضیحات ربات", "callback_data": "bot_identity_description"}],
        [{"text": "🗑 حذف تصویر پروفایل", "callback_data": "bot_identity_remove_photo", "style": "danger"}],
        [{"text": "🔙 بازگشت به پنل مدیریت", "callback_data": "admin_home"}],
    ])


def show_bot_identity(chat):
    try:
        me = api.get_me() or {}
        name = api.get_my_name() or {}
        description = api.get_my_description() or {}
        name_value = name.get("name", "-") if isinstance(name, dict) else name
        description_value = description.get("description", "-") if isinstance(description, dict) else description
        send(
            chat,
            "🤖 اطلاعات هویت ربات گام استایل\n\n"
            f"شناسه: {me.get('id', '-')}\n"
            f"نام کاربری: @{me.get('username', '-')}\n"
            f"نام نمایشی: {name_value or '-'}\n"
            f"توضیحات: {description_value or '-'}",
            bot_identity_menu()
        )
    except Exception:
        log.exception("Bot identity lookup failed")
        send(chat, "دریافت اطلاعات ربات ناموفق بود.", bot_identity_menu())



def discount_rule_type_keyboard():
    return inline([
        [{"text": "📊 درصدی", "callback_data": "discount_rule_type:percent"},
         {"text": "💵 مبلغ ثابت", "callback_data": "discount_rule_type:fixed"}],
        [{"text": "❌ لغو", "callback_data": "discount_rule_cancel", "style": "danger"}]
    ])


def discount_quick_type_keyboard():
    return inline([
        [{"text": "📊 درصدی", "callback_data": "discount_quick_type:percent"},
         {"text": "💵 مبلغ ثابت", "callback_data": "discount_quick_type:fixed"}],
        [{"text": "❌ لغو", "callback_data": "discount_quick_cancel", "style": "danger"}]
    ])


def discount_quick_scope_keyboard():
    return inline([
        [{"text": "🛍 همه محصولات", "callback_data": "discount_quick_scope:all"}],
        [{"text": "📦 محصول مشخص", "callback_data": "discount_quick_scope:product"}],
        [{"text": "🗂 دسته‌بندی", "callback_data": "discount_quick_scope:category"}],
        [{"text": "🛒 کل سبد خرید", "callback_data": "discount_quick_scope:cart"}],
        [{"text": "🚚 هزینه ارسال", "callback_data": "discount_quick_scope:shipping"}],
        [{"text": "❌ لغو", "callback_data": "discount_quick_cancel", "style": "danger"}]
    ])


def discount_quick_preview_text(payload):
    kind = "درصدی" if payload.get("discount_type") == "percent" else "مبلغ ثابت"
    amount = f"{float(payload['discount_value']) / 100:g}٪" if payload.get("discount_type") == "percent" else money(payload["discount_value"])
    scopes = {"all": "همه محصولات", "cart": "کل سبد خرید", "shipping": "هزینه ارسال",
              "product": "محصول مشخص", "category": "دسته‌بندی"}
    if payload.get("quick_all_products"):
        target_summary = f"تمام محصولات فعال ({len(payload.get('target_ids', []))} محصول)"
    elif payload.get("scope") in ("product", "category"):
        target_summary = discount_target_summary(payload)
        if len(target_summary) > 700:
            target_summary = target_summary[:697] + "..."
    else:
        target_summary = "همه موارد در محدوده انتخاب‌شده"
    return (
        "پیش‌نمایش تخفیف\n\n"
        f"نام: {payload['title']}\nنوع: {kind}\nمقدار: {amount}\n"
        f"محدوده: {'همه محصولات' if payload.get('quick_all_products') else scopes.get(payload.get('scope'), payload.get('scope'))}\n"
        f"موارد مشمول: {target_summary}\n\n"
        "تخفیف از قیمت فروش محاسبه می‌شود. در موارد دارای قیمت خرید، کف سود رعایت می‌شود؛ در موارد بدون قیمت خرید، سود قابل تضمین نیست.\n"
        "ثبت شود؟"
    )


def discount_rule_scope_keyboard():
    return inline([
        [{"text": "🛒 کل سبد خرید", "callback_data": "discount_rule_scope:cart"},
         {"text": "🚚 هزینه ارسال", "callback_data": "discount_rule_scope:shipping"}],
        [{"text": "📦 محصول مشخص", "callback_data": "discount_rule_scope:product"}],
        [{"text": "🧩 تنوع مشخص", "callback_data": "discount_rule_scope:variant"}],
        [{"text": "🗂 دسته‌بندی", "callback_data": "discount_rule_scope:category"}],
        [{"text": "❌ لغو", "callback_data": "discount_rule_cancel", "style": "danger"}]
    ])


def discount_target_picker(payload):
    scope = payload.get("scope")
    selected = set(str(x) for x in payload.get("target_ids", []))
    rows = []
    if scope == "category":
        products = db.list_products(active_only=True)
        categories = sorted({str(p.get("category") or "other") for p in products})
        for category in categories:
            label = CATEGORY_NAMES.get(category, category)
            mark = "☑️ " if category in selected else "▫️ "
            rows.append([{"text": mark + label, "callback_data": f"discount_target_toggle:category:{category}"}])
    elif scope == "product":
        for product in db.list_products(active_only=True):
            pid = str(product["id"])
            mark = "☑️ " if pid in selected else "▫️ "
            title = str(product.get("title") or f"محصول {pid}")[:35]
            rows.append([{"text": f"{mark}{title} · #{pid}", "callback_data": f"discount_target_toggle:product:{pid}"}])
    elif scope == "variant":
        product_id = safe_int(payload.get("target_product_id"))
        product = db.get_product(product_id) if product_id else None
        if not product:
            for item in db.list_products(active_only=True):
                rows.append([{"text": f"📦 {str(item.get('title') or 'محصول')[:40]} · #{item['id']}",
                              "callback_data": f"discount_target_variant_product:{item['id']}"}])
        else:
            for variant in db.get_variants(product_id, active_only=True):
                vid = str(variant["id"])
                mark = "☑️ " if vid in selected else "▫️ "
                title = str(variant.get("title") or f"تنوع {vid}")[:35]
                rows.append([{"text": f"{mark}{title} · #{vid}",
                              "callback_data": f"discount_target_toggle:variant:{vid}"}])
            rows.append([{"text": "🔙 انتخاب محصول دیگر", "callback_data": "discount_target_variant_back"}])
    rows.append([{"text": "✅ پایان انتخاب", "callback_data": "discount_targets_done", "style": "success"}])
    rows.append([{"text": "❌ لغو", "callback_data": "discount_rule_cancel", "style": "danger"}])
    return inline(rows)


def discount_target_summary(payload):
    scope = payload.get("scope")
    ids = [str(x) for x in payload.get("target_ids", [])]
    if not ids:
        return "انتخاب نشده"
    if scope == "category":
        return "، ".join(CATEGORY_NAMES.get(x, x) for x in ids)
    if scope == "product":
        names = {str(p["id"]): p.get("title", "") for p in db.list_products(active_only=False)}
        return "، ".join(f"{names.get(x, 'محصول')} (#{x})" for x in ids)
    if scope == "variant":
        names = {}
        for product in db.list_products(active_only=False):
            for variant in db.get_variants(product["id"], active_only=False):
                names[str(variant["id"])] = variant.get("title", "")
        return "، ".join(f"{names.get(x, 'تنوع')} (#{x})" for x in ids)
    return "همه"


def discount_rule_start_next(user, chat, payload):
    if payload.get("scope") in ("product", "variant", "category"):
        payload["target_ids"] = payload.get("target_ids") or []
        payload.pop("target_product_id", None)
        db.set_state(user, "admin_discount_rule_targets", payload)
        send(chat, "موارد مشمول تخفیف را انتخاب کن. برای انتخاب چند مورد، چند دکمه را بزن و در پایان «پایان انتخاب» را انتخاب کن.",
             discount_target_picker(payload))
    else:
        payload["target_ids"] = []
        db.set_state(user, "admin_discount_rule_min_order", payload)
        send(chat, "حداقل مبلغ سفارش برای فعال‌شدن تخفیف چقدر باشد؟\nمبلغ را به تومان وارد کن؛ ۰ یعنی بدون محدودیت.")


def discount_rule_preview_text(payload):
    kind = "درصدی" if payload.get("discount_type") == "percent" else "مبلغ ثابت"
    amount = f"{float(payload['discount_value']) / 100:g}٪" if payload.get("discount_type") == "percent" else money(payload["discount_value"])
    scopes = {"cart": "کل سبد خرید", "shipping": "هزینه ارسال", "product": "محصول مشخص", "variant": "تنوع مشخص", "category": "دسته‌بندی"}
    return (
        "پیش‌نمایش قانون تخفیف\n\n"
        f"نوع: {kind}\nمقدار: {amount}\n"
        f"محدوده: {scopes.get(payload.get('scope'), payload.get('scope'))}\n"
        f"هدف‌ها: {discount_target_summary(payload)}\n"
        f"حداقل مبلغ سفارش: {money(payload.get('min_order_amount', 0)) if payload.get('min_order_amount') else 'بدون محدودیت'}\n"
        f"حداقل تعداد کالا: {payload.get('min_quantity', 0) or 'بدون محدودیت'}\n"
        f"سقف تخفیف: {money(payload.get('max_discount', 0)) if payload.get('max_discount') else 'بدون سقف'}\n"
        f"نیاز به کد: {'بله' if payload.get('requires_code') else 'خیر'}\n"
        f"ترکیب با تخفیف دیگر: {'مجاز' if payload.get('allow_stacking') else 'غیرمجاز'}\n\n"
        "قانون با این مشخصات ثبت شود؟"
    )


def finish_discount_campaign(user, chat, payload):
    db.set_discount_campaign_status(
        payload["campaign_id"],
        "scheduled" if payload.get("scheduled") else "active"
    )
    db.admin_log(
        user, "discount_campaign_create",
        f"campaign_id={payload['campaign_id']};rule_id={payload['rule_id']}"
    )
    clear_state(user)
    send(chat, "✅ کمپین و قانون تخفیف با موفقیت ثبت و فعال شدند.", admin_home())




def show_discount_admin(chat):
    send(
        chat,
        "🏷 مدیریت تخفیف‌ها\n\n"
        "برای ساخت سریع، گزینه اول را بزن. تنظیمات پیچیده‌تر در بخش پیشرفته قرار دارند.",
        inline([
            [{"text": "➕ ساخت تخفیف ساده", "callback_data": "discount_quick_create"}],
            [{"text": "📋 مدیریت تخفیف‌های ثبت‌شده", "callback_data": "discount_campaigns"}],
            [{"text": "⚙️ ساخت تخفیف پیشرفته", "callback_data": "discount_campaign_create"}],
            [{"text": "🛡 تنظیمات کف سود", "callback_data": "discount_profit_settings"}],
            [{"text": "📊 گزارش عملکرد", "callback_data": "discount_report"}],
            [{"text": "🎨 استودیو محتوای کمپین", "callback_data": "campaign_studio_home"}],
            [{"text": "🔙 بازگشت", "callback_data": "admin_home"}]
        ])
    )


def show_discount_campaigns(chat):
    campaigns = db.list_discount_campaigns()
    labels = {"draft":"پیش‌نویس","scheduled":"زمان‌بندی‌شده","active":"فعال","paused":"متوقف","ended":"پایان‌یافته","archived":"بایگانی"}
    lines = ["📋 تخفیف‌های ثبت‌شده", "برای مشاهده و مدیریت، هر تخفیف را انتخاب کن.", ""]
    rows = []
    if not campaigns:
        lines.append("هنوز تخفیفی ثبت نشده است.")
    for item in campaigns[:15]:
        status = labels.get(item.get("status"), item.get("status", "نامشخص"))
        lines.append(f"#{item['id']} | {item['title']} | {status}")
        rows.append([{"text":f"🔎 مشاهده تخفیف #{item['id']}","callback_data":f"discount_campaign_view:{item['id']}"}])
    rows.append([{"text":"📘 راهنمای مدیریت تخفیف‌ها","callback_data":"discount_management_guide:0"}])
    rows.append([{"text":"🔙 بازگشت به تخفیف‌ها","callback_data":"discount_admin"}])
    send(chat,"\n".join(lines),inline(rows))


def show_discount_campaign_detail(chat, campaign_id):
    try:
        campaign_id = int(campaign_id)
    except (TypeError, ValueError):
        show_discount_campaigns(chat)
        return
    campaign = next(
        (item for item in db.list_discount_campaigns() if int(item["id"]) == campaign_id),
        None
    )
    if not campaign:
        send(chat, "تخفیف موردنظر پیدا نشد.", inline([[{"text":"🔙 فهرست تخفیف‌ها","callback_data":"discount_campaigns"}]]))
        return

    labels = {"draft":"پیش‌نویس","scheduled":"زمان‌بندی‌شده","active":"فعال","paused":"متوقف","ended":"پایان‌یافته","archived":"بایگانی"}
    status = labels.get(campaign.get("status"), campaign.get("status", "نامشخص"))
    starts_at = str(campaign.get("starts_at") or "").replace("T", " ")[:16] or "بدون محدودیت"
    ends_at = str(campaign.get("ends_at") or "").replace("T", " ")[:16] or "بدون محدودیت"
    max_uses = int(campaign.get("max_uses") or 0)
    max_per_customer = int(campaign.get("max_uses_per_customer") or 0)
    text = (
        f"🏷 جزئیات تخفیف #{campaign['id']}\n\n"
        f"نام: {campaign.get('title') or 'بدون نام'}\n"
        f"وضعیت: {status}\n"
        f"شروع: {starts_at}\n"
        f"پایان: {ends_at}\n"
        f"تعداد قوانین: {campaign.get('rules_count', 0)}\n"
        f"تعداد کدها: {campaign.get('codes_count', 0)}\n"
        f"سقف استفاده: {max_uses or 'نامحدود'}\n"
        f"سقف هر مشتری: {max_per_customer or 'نامحدود'}"
    )
    rows = []
    if campaign.get("status") == "archived":
        rows.append([{"text":"♻️ بازگردانی تخفیف","callback_data":f"discount_campaign_restore:{campaign['id']}"}])
    else:
        toggle_label = "⏸ توقف تخفیف" if campaign.get("status") in ("active", "scheduled") else "▶️ فعال‌سازی تخفیف"
        rows.extend([
            [{"text":"✏️ ویرایش تخفیف","callback_data":f"discount_campaign_edit:{campaign['id']}"}],
            [{"text":toggle_label,"callback_data":f"discount_campaign_toggle:{campaign['id']}"}],
            [{"text":"🗄 بایگانی تخفیف","callback_data":f"discount_campaign_archive:{campaign['id']}"}],
        ])
    rows.append([{"text":"🗑 حذف دائمی تخفیف","callback_data":f"discount_campaign_delete:{campaign['id']}","style":"danger"}])
    rows.append([{"text":"🔙 بازگشت به فهرست","callback_data":"discount_campaigns"}])
    send(chat, text, inline(rows))


def show_discount_management_guide(chat, page=0):
    pages = [
        (
            "📘 راهنمای مدیریت تخفیف‌ها | ۱ از ۴\n\n"
            "این بخش برای کنترل تخفیف‌هایی است که قبلاً ساخته‌ای. نام و وضعیت هر مورد در فهرست دیده می‌شود. "
            "برای دیدن جزئیات و عملیات، دکمه «مشاهده تخفیف» همان مورد را بزن.\n\n"
            "🔹 معنی وضعیت‌ها\n"
            "• پیش‌نویس: هنوز برای اجرا آماده یا فعال نشده است.\n"
            "• زمان‌بندی‌شده: برای بازه‌ای در آینده تنظیم شده است.\n"
            "• فعال: امکان اعمال تخفیف وجود دارد؛ البته تاریخ، ظرفیت و شرایط قانون هم باید معتبر باشند.\n"
            "• متوقف: موقتاً اعمال نمی‌شود.\n"
            "• پایان‌یافته: بازه زمانی آن تمام شده است.\n"
            "• بایگانی: از چرخه استفاده خارج شده، اما سوابقش حفظ شده است.\n\n"
            "نکته: فعال بودن وضعیت به‌تنهایی به معنی واجد شرایط بودن همه سفارش‌ها نیست؛ محدودیت‌های خود قانون همچنان بررسی می‌شوند."
        ),
        (
            "📘 راهنمای مدیریت تخفیف‌ها | ۲ از ۴\n\n"
            "⏸ توقف و ▶️ فعال‌سازی\n"
            "برای متوقف‌کردن موقت یک تخفیف، دکمه «توقف» همان ردیف را بزن. برای بازگرداندن آن به چرخه اجرا، «فعال‌سازی» را انتخاب کن. "
            "توقف، سابقه سفارش‌های قبلی را پاک نمی‌کند.\n\n"
            "✏️ ویرایش\n"
            "در ویرایش فعلی می‌توانی نام، تاریخ شروع، تاریخ پایان، سقف کل استفاده و سقف استفاده هر مشتری را تغییر بدهی. "
            "در هر مرحله طبق راهنمای ربات مقدار جدید را بفرست. نقطه (.) یعنی مقدار فعلی حفظ شود؛ خط تیره (-) برای حذف محدودیت تاریخ به‌کار می‌رود. "
            "در پایان، پیش‌نمایش را بررسی و فقط در صورت درستی تأیید کن.\n\n"
            "توجه: ویرایش فعلی برای تغییر نوع، مقدار یا محدوده قانون تخفیف نیست؛ برای چنین تغییری، تخفیف/کمپین جدید بساز."
        ),
        (
            "📘 راهنمای مدیریت تخفیف‌ها | ۳ از ۴\n\n"
            "🗄 بایگانی\n"
            "بایگانی یعنی خارج‌کردن تخفیف از استفاده جاری، نه پاک‌کردن دائمی اطلاعات. ربات پیش از انجام کار تأیید می‌گیرد. "
            "پس از بایگانی، سوابق سفارش و گزارش‌ها باقی می‌مانند.\n\n"
            "♻️ بازگردانی\n"
            "برای مورد بایگانی‌شده، دکمه بازگردانی را بزن. مورد بازگردانی‌شده ابتدا در وضعیت «متوقف» قرار می‌گیرد؛ "
            "پس از بررسی تاریخ‌ها و شرایط، در صورت نیاز آن را جداگانه فعال کن.\n\n"
            "⚠️ قبل از فعال‌سازی دوباره، حتماً قیمت‌ها، کف سود، تاریخ اعتبار و ظرفیت استفاده را بررسی کن. "
            "بازگردانی به معنی فعال‌شدن خودکار نیست."
        ),
        (
            "📘 راهنمای مدیریت تخفیف‌ها | ۴ از ۴\n\n"
            "🧭 روال پیشنهادی مدیریت\n"
            "۱) تخفیف موردنظر را با شناسه و نام پیدا کن.\n"
            "۲) وضعیت فعلی را بررسی کن.\n"
            "۳) برای توقف موقت از توقف استفاده کن؛ برای پایان‌دادن به نگهداری جاری از بایگانی استفاده کن.\n"
            "۴) هنگام ویرایش، پیش‌نمایش و مقادیر سقف و تاریخ را دقیق بخوان.\n"
            "۵) پس از بازگردانی، ابتدا شرایط را بررسی و سپس در صورت لزوم فعال‌سازی کن.\n\n"
            "🛡 نکات ایمنی\n"
            "• تخفیف نباید قیمت فروش را از کف سود مجاز پایین‌تر ببرد؛ موتور قیمت‌گذاری محدودیت سود را بررسی می‌کند.\n"
            "• تغییر وضعیت، سفارش‌های قدیمی را بازنویسی نمی‌کند.\n"
            "• اگر تخفیف در سفارش اعمال نشد، وضعیت، تاریخ، محدوده کالا، موجودی، سقف مصرف و شروط قانون را بررسی کن.\n"
            "• اگر گزینه‌ای در این راهنما با پیام فعلی ربات تفاوت داشت، پیام و دکمه‌های خود ربات ملاک است."
        )
    ]
    page = max(0, min(int(page), len(pages) - 1))
    rows = []
    nav = []
    if page > 0:
        nav.append({"text":"⬅️ قبلی","callback_data":f"discount_management_guide:{page-1}"})
    if page < len(pages) - 1:
        nav.append({"text":"بعدی ➡️","callback_data":f"discount_management_guide:{page+1}"})
    if nav:
        rows.append(nav)
    rows.append([{"text":"📋 بازگشت به فهرست تخفیف‌ها","callback_data":"discount_campaigns"}])
    send(chat, pages[page], inline(rows))


def show_discount_report(chat):
    rows = db.discount_report()
    lines = ["📊 گزارش عملکرد تخفیف‌ها", ""]
    if not rows:
        lines.append("هنوز تخفیف تأییدشده‌ای در سفارش‌ها ثبت نشده است.")
    for item in rows:
        lines.append(
            f"#{item['campaign_id']} | {item['title']}\n"
            f"سفارش‌های تأییدشده: {item['orders_count']} | "
            f"تخفیف تخصیص‌یافته: {money(item['discount_amount'])}"
        )
    send(chat, "\n\n".join(lines), inline([[{"text":"🔙 بازگشت به تخفیف‌ها","callback_data":"discount_admin"}]]))



def show_campaign_studio_campaigns(chat, page=0):
    campaigns = db.list_discount_campaigns()
    page_size = 8
    page = max(0, int(page))
    total_pages = max(1, (len(campaigns) + page_size - 1) // page_size)
    page = min(page, total_pages - 1)
    labels = {
        "draft": "پیش‌نویس", "scheduled": "زمان‌بندی‌شده",
        "active": "فعال", "paused": "متوقف", "ended": "پایان‌یافته",
        "archived": "بایگانی"
    }
    selected = campaigns[page * page_size:(page + 1) * page_size]
    lines = [
        "🎨 ساخت محتوای جشنواره",
        "",
        "۱) کمپین را انتخاب کن",
        "۲) محصول را انتخاب کن",
        "۳) تصویر را بفرست",
        "۴) پیش‌نمایش و انتشار",
    ]
    rows = []
    for item in selected:
        title = str(item.get("title") or "کمپین")[:32]
        status = labels.get(item.get("status"), item.get("status") or "نامشخص")
        rows.append([{
            "text": f"🎯 {title} | {status}",
            "callback_data": f"campaign_studio_select:{int(item['id'])}"
        }])
    nav = []
    if page > 0:
        nav.append({"text": "⬅️ قبلی", "callback_data": f"campaign_studio_page:{page-1}"})
    if page + 1 < total_pages:
        nav.append({"text": "بعدی ➡️", "callback_data": f"campaign_studio_page:{page+1}"})
    if nav:
        rows.append(nav)
    ready_count = db.count_campaign_studio_queue(status="ready")
    rows.append([{"text": f"🗂 صف انتشار ({ready_count} آماده)", "callback_data": "campaign_studio_queue"}])
    rows.append([{"text": "🔙 بازگشت به تخفیف‌ها", "callback_data": "discount_admin"}])
    if not campaigns:
        lines.append("\nهنوز کمپینی ثبت نشده است.")
    else:
        lines.append(f"\nصفحه {page + 1} از {total_pages}")
    send(chat, "\n".join(lines), inline(rows))


def show_campaign_studio_items(chat, campaign_id, page=0):
    result = db.get_campaign_studio_items(campaign_id)
    if not result:
        send(chat, "کمپین پیدا نشد.", inline([[{"text": "🔙 فهرست کمپین‌ها", "callback_data": "campaign_studio_home"}]]))
        return
    items = result.get("items") or []
    if not items:
        note = campaign_studio.format_empty_campaign_diagnostics(result)
        send(chat, note, inline([[{"text": "🔙 فهرست کمپین‌ها", "callback_data": "campaign_studio_home"}]]))
        return

    page_size = 8
    page = max(0, int(page))
    total_pages = max(1, (len(items) + page_size - 1) // page_size)
    page = min(page, total_pages - 1)
    selected = items[page * page_size:(page + 1) * page_size]
    campaign = result.get("campaign") or {}
    ready = published = missing = 0
    rows = []
    for offset, item in enumerate(selected, start=page * page_size):
        asset = db.get_campaign_studio_asset(campaign_id, item["variant_id"])
        status = campaign_studio.asset_status_label(asset)
        if status == "آماده انتشار":
            ready += 1
        elif status == "منتشرشده":
            published += 1
        else:
            missing += 1
        rows.append([{
            "text": f"{str(item['product_title'])[:19]} | {str(item['variant_title'])[:12]} · {status}",
            "callback_data": f"campaign_studio_item:{int(campaign_id)}:{offset}"
        }])

    lines = [
        f"🎯 {campaign.get('title') or 'جشنواره'}",
        "",
        f"محصولات: {len(items)}",
        f"🟡 آماده: {ready} در این صفحه",
        f"✅ منتشرشده: {published} در این صفحه",
        f"⚪ بدون تصویر: {missing} در این صفحه",
        "",
        "برای ساخت یا اصلاح تصویر، محصول را انتخاب کن."
    ]
    nav = []
    if page > 0:
        nav.append({"text": "⬅️ قبلی", "callback_data": f"campaign_studio_items:{campaign_id}:{page-1}"})
    if page + 1 < total_pages:
        nav.append({"text": "بعدی ➡️", "callback_data": f"campaign_studio_items:{campaign_id}:{page+1}"})
    if nav:
        rows.append(nav)
    rows.append([{"text": "🗂 صف انتشار", "callback_data": "campaign_studio_queue"}])
    rows.append([{"text": "🔙 فهرست کمپین‌ها", "callback_data": "campaign_studio_home"}])
    send(chat, "\n".join(lines), inline(rows))

def send_campaign_studio_preview(user, chat, payload):
    result = db.get_campaign_studio_items(payload.get("campaign_id"))
    if not result:
        clear_state(user)
        send(chat, "کمپین پیدا نشد.", admin_home())
        return
    campaign = result["campaign"]
    items = result.get("items") or []
    if not items:
        clear_state(user)
        note = campaign_studio.format_empty_campaign_diagnostics(result)
        send(chat, note, inline([[{"text": "🔙 فهرست کمپین‌ها", "callback_data": "campaign_studio_home"}]]))
        return

    index = max(0, min(int(payload.get("index", 0)), len(items) - 1))
    payload["index"] = index
    item = items[index]
    saved_asset = db.get_campaign_studio_asset(payload.get("campaign_id"), item["variant_id"])
    status = campaign_studio.asset_status_label(saved_asset)
    if saved_asset and status == "آماده انتشار" and not payload.get("custom_image_file_id"):
        payload["custom_image_file_id"] = saved_asset.get("image_file_id") or ""
    elif status == "منتشرشده":
        payload["custom_image_file_id"] = ""
    db.set_state(user, "admin_campaign_studio", payload)

    can_publish = bool(result.get("publishable") and item.get("code_publishable", True) and status != "منتشرشده")
    lines = [
        f"🎯 {campaign.get('title') or 'جشنواره'}",
        "",
        f"📦 محصول: {item['product_title']}",
        f"تنوع: {item['variant_title']}",
        f"قیمت اصلی: {money(item['old_price'])}",
        f"قیمت جشنواره: {money(item['new_price'])}",
        f"میزان تخفیف: {money(item['discount_amount'])}",
        f"درصد تخفیف: {int(item.get('discount_percent') or 0)}٪",
        "",
        f"وضعیت محتوا: {status}",
    ]
    if item.get("cost_unknown"):
        lines.append("⚠️ قیمت خرید ثبت نشده؛ سود قابل تضمین نیست.")
    if item.get("code"):
        lines.append(f"کد تخفیف: {item['code']}")
    if item.get("conditions"):
        lines.append("شرایط: " + " | ".join(item["conditions"]))
    if status == "منتشرشده":
        lines.extend(["", "این محصول قبلاً منتشر شده و تصویر آن قابل جایگزینی نیست."])
    elif not payload.get("custom_image_file_id"):
        lines.extend(["", "برای تکمیل این محصول، تصویر نهایی را با دکمه زیر ارسال کن."])
    if not can_publish and status != "منتشرشده":
        lines.extend(["", "⚠️ کمپین یا کد تخفیف اکنون شرایط انتشار ندارد."])
    lines.extend(["", f"محصول {index + 1} از {len(items)}"])

    rows = []
    if status != "منتشرشده":
        image_label = "🔄 تعویض تصویر" if status == "آماده انتشار" else "📷 ارسال تصویر"
        rows.append([{"text": image_label, "callback_data": "campaign_studio_image"}])
    rows.append([{"text": "📋 فهرست محصولات کمپین", "callback_data": f"campaign_studio_items:{payload['campaign_id']}:{index // 8}"}])
    rows.append([{"text": "🗂 صف انتشار", "callback_data": "campaign_studio_queue"}])
    send(chat, "\n".join(lines)[:3500], inline(rows))

    image_id = str(payload.get("custom_image_file_id") or "").strip()
    if image_id and status == "آماده انتشار":
        preview_caption = campaign_studio_caption(campaign, item, index, len(items), can_publish)
        preview_rows = []
        if can_publish:
            preview_rows.append([{"text": "📣 انتشار در کانال", "callback_data": "campaign_studio_publish"}])
        preview_rows.append([{"text": "🔄 تعویض تصویر", "callback_data": "campaign_studio_image"}])
        preview_rows.append([{"text": "📋 فهرست محصولات", "callback_data": f"campaign_studio_items:{payload['campaign_id']}:{index // 8}"}])
        try:
            api.send_photo(chat, image_id, caption=preview_caption, keyboard=inline(preview_rows))
        except Exception:
            log.exception("Campaign image preview failed")
            send(chat, "نمایش تصویر ناموفق بود؛ تصویر را دوباره ارسال کن.")

def campaign_studio_caption(campaign, item, index, total, publishable):
    lines = [
        f"🎉 {campaign.get('title') or 'جشنواره گام استایل'}",
        f"📦 {item['product_title']} | {item['variant_title']}",
        f"قیمت قبلی: {money(item['old_price'])}",
        f"قیمت جشنواره: {money(item['new_price'])}",
        f"تخفیف: {int(item.get('discount_percent') or 0)}٪",
    ]
    if item.get("cost_unknown"):
        lines.append("⚠️ قیمت خرید ثبت نشده؛ سود قابل تضمین نیست.")
    if item.get("code"):
        lines.append(f"کد تخفیف: {item['code']}")
    if item.get("conditions"):
        lines.append("شرایط: " + " | ".join(item["conditions"]))
    return "\n".join(lines)[:1000]


def show_campaign_studio_queue(chat, page=0):
    page_size = 8
    page = max(0, int(page))
    total = db.count_campaign_studio_queue()
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, total_pages - 1)
    entries = db.list_campaign_studio_queue(limit=page_size, offset=page * page_size)
    ready = db.count_campaign_studio_queue(status="ready")
    published = db.count_campaign_studio_queue(status="published")
    lines = ["🗂 صف دائمی انتشار جشنواره", "", f"آماده انتشار: {ready}", f"منتشرشده: {published}", ""]
    rows = []
    for entry in entries:
        item = entry.get("item") or {}
        status_label = "🟡 آماده" if entry.get("status") == "ready" else "✅ منتشرشده"
        caption_state = "کپشن اختصاصی ثبت شده" if entry.get("custom_caption") else "کپشن پیش‌فرض"
        lines.append(
            f"#{entry['id']} | {entry.get('campaign_title') or 'کمپین'}\n"
            f"{item.get('product_title') or 'محصول'} | {item.get('variant_title') or 'تنوع'} | {status_label}\n"
            f"✍️ {caption_state}"
        )
        if entry.get("status") == "ready":
            rows.append([{"text": f"✍️ کپشن #{entry['id']}", "callback_data": f"campaign_studio_queue_caption:{entry['id']}"}])
            rows.append([{"text": f"📣 انتشار همین عکس #{entry['id']}", "callback_data": f"campaign_studio_queue_publish_one:{entry['id']}"}])
    if ready:
        rows.append([{"text": f"📣 انتشار همه موارد آماده ({ready})", "callback_data": "campaign_studio_queue_publish_all"}])
    nav = []
    if page > 0:
        nav.append({"text": "⬅️ قبلی", "callback_data": f"campaign_studio_queue_page:{page-1}"})
    if page + 1 < total_pages:
        nav.append({"text": "بعدی ➡️", "callback_data": f"campaign_studio_queue_page:{page+1}"})
    if nav:
        rows.append(nav)
    rows.append([{"text": "🗑 ریست کامل صف انتشار", "callback_data": "campaign_studio_queue_reset"}])
    rows.append([{"text": "🔙 بازگشت به استودیو", "callback_data": "campaign_studio_home"}])
    if not entries:
        lines.append("هنوز تصویری در صف ذخیره نشده است.")
    else:
        lines.append(f"\nصفحه {page+1} از {total_pages}")
    send(chat, "\n".join(lines), inline(rows))


def publish_campaign_studio_queue_item(user, chat, queue_id):
    entry = db.get_campaign_studio_queue_item(queue_id, ready_only=True)
    if not entry:
        send(chat, "این تصویر در صف آماده انتشار نیست یا قبلاً منتشر شده است.", inline([[{"text": "🗂 بازگشت به صف", "callback_data": "campaign_studio_queue"}]]))
        return
    try:
        campaign_id = int(entry["campaign_id"])
        variant_id = int(entry["variant_id"])
        current = db.get_campaign_studio_items(campaign_id)
        if not current or not current.get("publishable"):
            raise ValueError("کمپین اکنون شرایط انتشار ندارد.")
        item = next((x for x in current.get("items", []) if int(x.get("variant_id", 0)) == variant_id), None)
        if not item or not item.get("code_publishable", True):
            raise ValueError("محصول یا کد تخفیف دیگر شرایط انتشار ندارد.")
        image_id = str(entry.get("image_file_id") or "").strip()
        if not image_id:
            raise ValueError("تصویر ذخیره‌شده معتبر نیست.")
        bot_username = str(getattr(config, "BOT_USERNAME", "")).strip().lstrip("@")
        if not bot_username:
            raise ValueError("شناسه ربات فروشگاه تنظیم نشده است.")
        caption = str(entry.get("custom_caption") or "").strip() or campaign_studio_caption(current["campaign"], item, 0, len(current.get("items") or []), True)
        if len(caption) > 1000:
            raise ValueError("کپشن از محدودیت مجاز بیشتر است؛ آن را ویرایش کن.")
        product_url = f"https://ble.ir/{bot_username}?start=product_{int(item['product_id'])}"
        keyboard = inline([[{"text": "🛒 مشاهده و خرید محصول", "url": product_url}]])
        api.send_photo(config.CHANNEL_ID, image_id, caption=caption, keyboard=keyboard)
        if not db.mark_campaign_studio_asset_published(entry["id"]):
            raise RuntimeError("وضعیت صف پس از ارسال تغییر نکرد.")
        db.admin_log(user, "campaign_studio_queue_publish_one", f"queue_id={entry['id']};campaign_id={campaign_id};variant_id={variant_id}")
        send(chat, "✅ همین تصویر با کپشن اختصاصی خودش در کانال منتشر شد.", inline([[{"text": "🗂 بازگشت به صف انتشار", "callback_data": "campaign_studio_queue"}]]))
    except Exception as exc:
        log.exception("Single campaign queue publication failed: %s", queue_id)
        send(chat, f"انتشار این تصویر انجام نشد: {str(exc)[:180]}", inline([[{"text": "🗂 بازگشت به صف انتشار", "callback_data": "campaign_studio_queue"}]]))


def publish_campaign_studio_queue(user, chat):
    entries = db.list_campaign_studio_queue(status="ready", limit=100)
    success = skipped = failed = 0
    bot_username = str(getattr(config, "BOT_USERNAME", "")).strip().lstrip("@")
    if not bot_username:
        send(chat, "شناسه ربات فروشگاه تنظیم نشده است؛ انتشار انجام نشد.")
        return
    for entry in entries:
        try:
            campaign_id = int(entry["campaign_id"])
            variant_id = int(entry["variant_id"])
            current = db.get_campaign_studio_items(campaign_id)
            if not current or not current.get("publishable"):
                skipped += 1
                continue
            item = next((x for x in current.get("items", []) if int(x.get("variant_id", 0)) == variant_id), None)
            if not item or not item.get("code_publishable", True):
                skipped += 1
                continue
            image_id = str(entry.get("image_file_id") or "").strip()
            if not image_id:
                skipped += 1
                continue
            caption = str(entry.get("custom_caption") or "").strip() or campaign_studio_caption(current["campaign"], item, 0, len(current.get("items") or []), True)
            product_url = f"https://ble.ir/{bot_username}?start=product_{int(item['product_id'])}"
            keyboard = inline([[{"text": "🛒 مشاهده و خرید محصول", "url": product_url}]])
            api.send_photo(config.CHANNEL_ID, image_id, caption=caption, keyboard=keyboard)
            if db.mark_campaign_studio_asset_published(entry["id"]):
                success += 1
            db.admin_log(user, "campaign_studio_queue_publish", f"queue_id={entry['id']};campaign_id={campaign_id};variant_id={variant_id}")
        except Exception:
            failed += 1
            log.exception("Campaign queue publication failed: %s", entry.get("id"))
    send(chat, "📣 نتیجه انتشار صف جشنواره\n\n" + f"✅ منتشرشده: {success}\n⏭ ردشده به‌دلیل نامعتبر بودن کمپین/محصول: {skipped}\n❌ ناموفق: {failed}",
         inline([[{"text": "🗂 بازگشت به صف انتشار", "callback_data": "campaign_studio_queue"}]]))


def publish_campaign_studio_item(user, chat, payload):
    result = db.get_campaign_studio_items(payload.get("campaign_id"))
    if not result or not result.get("publishable"):
        send(chat, "این کمپین اکنون فعال یا در بازه انتشار نیست؛ انتشار انجام نشد.")
        return False
    items = result.get("items") or []
    index = int(payload.get("index", 0))
    if index < 0 or index >= len(items):
        send(chat, "محصول انتخاب‌شده معتبر نیست.")
        return False
    item = items[index]
    image_id = str(payload.get("custom_image_file_id") or "").strip()
    if not image_id:
        send(chat, "ابتدا تصویر ساخته‌شده را ارسال کن.")
        return False
    if not item.get("code_publishable", True):
        send(chat, "زمان اعتبار یا ظرفیت کد این تخفیف برای انتشار مناسب نیست.")
        return False
    try:
        bot_username = str(getattr(config, "BOT_USERNAME", "")).strip().lstrip("@")
        if not bot_username:
            raise ValueError("شناسه ربات فروشگاه تنظیم نشده است.")
        caption = campaign_studio_caption(
            result["campaign"], item, index, len(items), True
        )
        product_url = f"https://ble.ir/{bot_username}?start=product_{int(item['product_id'])}"
        keyboard = inline([[{"text": "🛒 مشاهده و خرید محصول", "url": product_url}]])
        api.send_photo(config.CHANNEL_ID, image_id, caption=caption, keyboard=keyboard)
        saved = db.get_campaign_studio_asset(payload.get("campaign_id"), item.get("variant_id"))
        if saved:
            db.mark_campaign_studio_asset_published(saved["id"])
        db.admin_log(
            user, "campaign_studio_publish",
            f"campaign_id={payload['campaign_id']};product_id={item['product_id']};variant_id={item['variant_id']}"
        )
        send(chat, "✅ تصویر و اطلاعات محصول در کانال منتشر شد.")
        return True
    except Exception as exc:
        log.exception("Campaign content publication failed")
        send(chat, f"انتشار ناموفق بود: {str(exc)[:180]}")
        return False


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



def jalali_to_gregorian(jy, jm, jd):
    """Convert a Jalali date to Gregorian without third-party dependencies."""
    breaks = [-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210,
              1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178]
    if jy < breaks[0] or jy >= breaks[-1]:
        raise ValueError("سال شمسی خارج از محدوده معتبر است.")
    gy = jy + 621
    leap_j, jp, jump = -14, breaks[0], 0
    for jm_break in breaks[1:]:
        jump = jm_break - jp
        if jy < jm_break:
            break
        leap_j += (jump // 33) * 8 + (jump % 33) // 4
        jp = jm_break
    n = jy - jp
    leap_j += (n // 33) * 8 + ((n % 33) + 3) // 4
    if jump % 33 == 4 and jump - n == 4:
        leap_j += 1
    leap_g = gy // 4 - (((gy // 100) + 1) * 3 // 4) - 150
    march = 20 + leap_j - leap_g
    offset = (jm - 1) * 31 + jd - 1 if jm <= 7 else 186 + (jm - 7) * 30 + jd - 1
    return datetime(gy, 3, march) + timedelta(days=offset)


def parse_jalali_campaign_date(value, end_exclusive=False):
    raw = normalize_digits(value).strip()
    if raw in ("-", "ندارد", "بدون محدودیت", "بدون تاریخ"):
        return ""
    match = re.fullmatch(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", raw)
    if not match:
        raise ValueError("تاریخ را به شکل ۱۴۰۵/۰۹/۲۸ وارد کن؛ برای تاریخ نامحدود، - بفرست.")
    jy, jm, jd = map(int, match.groups())
    if not 1 <= jm <= 12 or not 1 <= jd <= (31 if jm <= 6 else 30):
        raise ValueError("روز یا ماه شمسی معتبر نیست.")
    if jm == 12:
        year_days = (jalali_to_gregorian(jy + 1, 1, 1) - jalali_to_gregorian(jy, 1, 1)).days
        if jd > year_days - 336:
            raise ValueError("روز واردشده در اسفند این سال معتبر نیست.")
    gregorian = jalali_to_gregorian(jy, jm, jd)
    if end_exclusive:
        gregorian += timedelta(days=1)
    iran_local = gregorian.replace(tzinfo=timezone(timedelta(hours=3, minutes=30)))
    return iran_local.astimezone(timezone.utc).isoformat()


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
# ابزار ویژگی‌ها
# ==================================================

CATEGORY_NAMES = {
    "clothing": "👕 پوشاک",
    "shoes": "👟 کفش",
    "watches": "⌚ ساعت",
    "watch": "⌚ ساعت",
    "other": "📦 سایر"
}


PRODUCT_ATTRIBUTE_FIELDS = {
    "clothing": [
        ("brand", "برند"),
        ("model", "مدل"),
        ("material", "جنس"),
        ("suitable_for", "مناسب برای"),
        ("season", "فصل"),
        ("pattern", "طرح"),
    ],
    "shoes": [
        ("brand", "برند"),
        ("model", "مدل"),
        ("material", "جنس"),
        ("shoe_type", "نوع کفش"),
        ("sole_material", "جنس زیره"),
        ("suitable_for", "مناسب برای"),
    ],
    "watches": [
        ("brand", "برند"),
        ("model", "مدل"),
        ("color", "رنگ"),
        ("strap_material", "جنس بند"),
        ("case_material", "جنس قاب"),
        ("movement", "نوع موتور"),
        ("display_type", "نوع نمایشگر"),
        ("water_resistance", "مقاومت در برابر آب"),
        ("dial_diameter", "قطر صفحه"),
        ("suitable_for", "مناسب برای"),
    ],
    "other": []
}


VARIANT_ATTRIBUTE_FIELDS = {
    "clothing": [
        ("size", "سایز"),
        ("color", "رنگ"),
    ],
    "shoes": [
        ("size", "سایز"),
        ("color", "رنگ"),
    ],
    "watches": [
        ("color", "رنگ"),
    ],
    "other": []
}


def category_keyboard():
    return inline([
        [
            {"text": "👕 پوشاک", "callback_data": "add_category:clothing"},
            {"text": "👟 کفش", "callback_data": "add_category:shoes"}
        ],
        [
            {"text": "⌚ ساعت", "callback_data": "add_category:watches"},
            {"text": "📦 سایر", "callback_data": "add_category:other"}
        ],
        [
            {"text": "❌ لغو", "callback_data": "cancel", "style": "danger"}
        ]
    ])


def parse_attributes_text(text):
    """
    ورودی:
    برند: نایک
    رنگ: مشکی
    جنس: پنبه

    یا:
    برند=نایک
    رنگ=مشکی
    """
    result = {}

    for line in str(text or "").splitlines():
        line = line.strip()

        if not line:
            continue

        if ":" in line:
            key, value = line.split(":", 1)
        elif "=" in line:
            key, value = line.split("=", 1)
        else:
            continue

        key = key.strip()
        value = value.strip()

        if key and value:
            result[key] = value

    return result



# ==================================================
# دریافت محصول از روی کپشن اصلی
# ==================================================

def parse_caption_product(caption):
    raw = str(caption or "")
    lines = [line.strip() for line in raw.splitlines() if line.strip()]

    title = ""
    for line in lines:
        normalized = normalize_digits(line)
        if re.fullmatch(r"[#＃]?\s*\d{3,}", normalized):
            continue
        if ("ID" in line.upper() or "کد" in line or "شناسه" in line) and re.search(r"\d", normalized):
            continue
        if re.search(r"\d[\d,٬.]*\s*(تومان|تومن)", normalized) or line.startswith(("#", "＃")):
            continue
        title = line[:120]
        break
    if not title:
        title = "محصول جدید"

    lower = raw.lower()
    category = "other"
    if any(w in lower for w in ("ساعت", "موتور", "کرنومتر", "قطر صفحه", "ضدآب", "ضد آب")):
        category = "watch"
    elif any(w in lower for w in ("کفش", "کتانی", "صندل", "بوت", "اسنیکر")):
        category = "shoes"
    elif any(w in lower for w in ("تیشرت", "تی‌شرت", "پیراهن", "شلوار", "هودی", "مانتو", "لباس", "پوشاک")):
        category = "clothing"

    def amount_of(value):
        normalized = normalize_digits(value)
        match = re.search(r"([0-9][0-9,٬.]*)", normalized)
        if not match:
            return None
        digits = re.sub(r"[^0-9]", "", match.group(1))
        return int(digits) if digits and int(digits) > 0 else None

    components = []
    total_price = None
    ignored = {
        "برند", "مدل", "رنگ", "سایز", "جنس", "جنس بند",
        "جنس قاب", "نوع موتور", "قطر صفحه", "مناسب برای",
        "ضدآب", "ضد آب", "قیمت"
    }
    seen_component_names = set()
    parse_error = None

    for line in lines:
        normalized = normalize_digits(line)
        parts = re.split(r"[:：=]", normalized, maxsplit=1)
        if len(parts) != 2:
            continue

        key, value = parts[0].strip(), parts[1].strip()
        amount = amount_of(value)
        if not amount:
            continue

        compact_key = re.sub(r"\s+", "", key)
        if any(token in compact_key for token in ("قیمتکل", "کلست", "قیمتنهایی")):
            total_price = amount
            continue

        if key in ignored or not ("تومان" in value or "تومن" in value):
            continue

        normalized_name = " ".join(key.casefold().split())
        if normalized_name in seen_component_names:
            parse_error = (
                f"نام جزء «{key}» در کپشن تکرار شده است. "
                "ثبت را با /cancel لغو کن و محصول را با نام‌های متفاوت دوباره ثبت کن."
            )
            continue

        seen_component_names.add(normalized_name)
        components.append({"title": key[:60], "price": amount})

    if len(components) < 2:
        components = []

    price = total_price
    if not components and price is None:
        for line in lines:
            if any(w in line for w in ("قیمت", "تومان", "تومن")):
                price = amount_of(line)
                if price:
                    break

    labels = {
        "برند": "brand", "مدل": "model", "رنگ": "color",
        "سایز": "size", "جنس": "material", "جنس بند": "strap_material",
        "جنس قاب": "case_material", "نوع موتور": "movement",
        "قطر صفحه": "dial_diameter", "مناسب برای": "suitable_for",
        "ضدآب": "water_resistance", "ضد آب": "water_resistance"
    }
    attributes = {}
    for line in lines:
        parts = re.split(r"[:：=]", line, maxsplit=1)
        if len(parts) != 2:
            continue
        key, value = parts[0].strip().replace(" ", ""), parts[1].strip()
        for label, field in labels.items():
            if key == label.replace(" ", "") and value:
                attributes[field] = value
                break

    return {
        "title": title,
        "category": category,
        "price": price,
        "components": components,
        "attributes": attributes,
        "error": parse_error
    }




def begin_product_intake(user, chat):
    if not admin_required(user):
        send(chat, "دسترسی مدیریت معتبر نیست.")
        return

    set_admin_state(
        user,
        "admin_product_intake_collect",
        {"images": [], "caption": ""}
    )
    send(
        chat,
        "📥 ثبت محصول با کپشن اصلی\n\n"
        "۱) عکس اول را همراه کپشن اصلی محصول بفرست.\n"
        "۲) عکس‌های بعدی را هم پشت‌سرهم ارسال کن.\n"
        "۳) وقتی تمام شد، «پایان تصاویر» را بفرست.\n\n"
        "کپشن اصلی بدون بازنویسی ذخیره و در کانال منتشر می‌شود.\n"
        "برای لغو: /cancel"
    )


def show_product_intake_preview(user, chat, payload):
    images = payload.get("images") or []
    if not images or not payload.get("caption"):
        send(chat, "تصویر یا کپشن اصلی محصول ناقص است.")
        return
    parsed = payload.get("parsed") or {}
    price = safe_int(payload.get("price"))
    category_label = CATEGORY_NAMES.get(parsed.get("category", "other"), "📦 سایر")
    components = payload.get("bundle_components") or []
    if components:
        lines = "\n".join(f"• {x['title']}: {money(x['price'])} | موجودی: {safe_int(x.get('stock'))}" for x in components)
        price_line = f"قیمت کل ست: {money(price)}"
        stock_line = "موجودی قابل فروش کل ست: " + str(min((safe_int(x.get("stock")) for x in components), default=0))
        extra = f"\nاجزای ست:\n{lines}\n{stock_line}\n"
    else:
        price_line = f"قیمت: {money(price)}"
        stock_line = f"موجودی اولیه: {safe_int(payload.get('stock'))}"
        extra = ""
    preview = (
        "🔎 پیش‌نمایش محصول\n\n"
        f"عنوان استخراج‌شده: {parsed.get('title') or 'محصول جدید'}\n"
        f"دسته‌بندی: {category_label}\n{price_line}\n{stock_line}\n"
        f"تعداد تصاویر: {len(images)}\n"
        f"ویژگی‌های استخراج‌شده: {len(parsed.get('attributes') or {})} مورد\n{extra}\n"
        "کپشن اصلی که عیناً ذخیره و منتشر می‌شود:\n" + str(payload.get("caption"))
    )
    keyboard = inline([
        [{"text": "✅ تأیید و ثبت محصول", "callback_data": "product_intake_confirm", "style": "success"}],
        [{"text": "❌ لغو ثبت", "callback_data": "product_intake_cancel", "style": "danger"}],
    ])
    set_admin_state(user, "admin_product_intake_preview", payload)
    send(chat, preview, keyboard)



def finish_product_intake_images(user, chat, payload):
    if not payload.get("images"):
        send(chat, "هنوز تصویری دریافت نشده است.")
        return
    if not payload.get("caption"):
        send(chat, "کپشن اصلی روی عکس اول پیدا نشد. عملیات را لغو و عکس اول را همراه کپشن دوباره ارسال کن.")
        return
    parsed = parse_caption_product(payload["caption"])
    if parsed.get("error"):
        send(chat, parsed["error"])
        return
    payload["parsed"] = parsed
    components = parsed.get("components") or []
    if components:
        payload["bundle_components"] = components
        if not parsed.get("price"):
            set_admin_state(user, "admin_product_intake_price", payload)
            send(chat, "قیمت کل ست در کپشن مشخص نیست. قیمت کل ست را به تومان وارد کن:")
            return
        payload["price"] = parsed["price"]
        payload["component_stock_index"] = 0
        set_admin_state(user, "admin_product_intake_component_stock", payload)
        send(chat, f"قیمت کل ست: {money(payload['price'])}\nموجودی اولیه «{components[0]['title']}» را وارد کن:")
        return
    if not parsed.get("price"):
        set_admin_state(user, "admin_product_intake_price", payload)
        send(chat, "قیمت محصول در کپشن به‌طور مطمئن پیدا نشد. قیمت را به تومان وارد کن:")
        return
    payload["price"] = parsed["price"]
    set_admin_state(user, "admin_product_intake_stock", payload)
    send(chat, f"قیمت استخراج‌شده: {money(parsed['price'])}\nموجودی اولیه محصول را وارد کن:")



def attrs_to_text(attributes):
    if not attributes:
        return ""

    if isinstance(attributes, str):
        try:
            attributes = json.loads(attributes)
        except Exception:
            return attributes

    if not isinstance(attributes, dict):
        return ""

    return "\n".join(
        f"{key}: {value}"
        for key, value in attributes.items()
        if str(value).strip()
    )


def pretty_attributes(attributes):
    if not attributes:
        return ""

    if isinstance(attributes, str):
        try:
            attributes = json.loads(attributes)
        except Exception:
            return attributes

    if not isinstance(attributes, dict):
        return ""

    lines = []

    for key, value in attributes.items():
        if not str(value).strip():
            continue

        lines.append(f"• {key}: {value}")

    return "\n".join(lines)


def product_category(product):
    category = str(product.get("category") or "other").strip()
    return CATEGORY_NAMES.get(category, "📦 سایر")


def product_attributes_text(product):
    attrs = product.get("attributes") or product.get("attributes_json") or {}
    text = pretty_attributes(attrs)

    if not text:
        return ""

    return "📋 ویژگی‌های محصول:\n" + text


def variant_attributes_text(variant):
    attrs = variant.get("attributes") or variant.get("attributes_json") or {}
    text = pretty_attributes(attrs)

    if not text:
        return ""

    return text


# ==================================================
# اعتبارسنجی هش رمز مدیریت
# ==================================================

def parse_admin_hash(stored_hash):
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

    if len(salt_hex) != 32 or len(digest_hex) != 64:
        raise ValueError("Invalid hash length")

    try:
        salt = bytes.fromhex(salt_hex)
        expected_digest = bytes.fromhex(digest_hex)
    except ValueError:
        raise ValueError("Invalid hexadecimal data")

    return iterations, salt, expected_digest


def verify_admin_hash(pin, stored_hash):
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
    products = db.list_products(active_only=True)[:2]

    rows = []

    for product in products:
        category = product_category(product)

        rows.append([{
            "text": f"{category} | 🛍 {product['title']}",
            "callback_data": f"product:{product['id']}"
        }])

    rows.append([{
        "text": "👨‍💻 سازنده ربات | تیم فنی فروشگاه گام استایل",
        "url": "https://ble.ir/javad313_P"
    }])

    rows.append([{
        "text": "📢 کانال فروشگاه | @gam_style",
        "url": "https://ble.ir/gam_style"
    }])

    if not products:
        send(
            chat,
            "🛍 محصولات فروشگاه\n\n"
            "فعلاً محصول فعالی برای نمایش وجود ندارد.",
            inline(rows)
        )
        return

    send(
        chat,
        "🛍 محصولات فروشگاه\n\n"
        "برای دیدن محصولات بیشتر به کانال فروشگاه ما مراجعه کنید. ",
        inline(rows)
    )


def show_product(chat, product_id):
    product = db.get_product(product_id)

    if not product or not product.get("active"):
        send(chat, "این محصول وجود ندارد یا غیرفعال شده است.")
        return

    options = db.get_variants(product_id, active_only=True)

    text_parts = [
        f"🛍 {product['title']}",
        "",
        f"دسته‌بندی: {product_category(product)}",
        ""
    ]

    description = product.get("description") or ""

    if description:
        text_parts.extend([
            "📝 توضیحات:",
            description,
            ""
        ])

    attrs = product_attributes_text(product)

    if attrs:
        text_parts.extend([
            attrs,
            ""
        ])

    text_parts.append("برای انتخاب تنوع موردنظر، گزینه را انتخاب کنید:")

    caption = "\n".join(text_parts)

    if not options:
        send(
            chat,
            caption + "\n\n❌ در حال حاضر تنوع فعالی برای این محصول وجود ندارد.",
            inline([[
                {
                    "text": "🔙 بازگشت به محصولات",
                    "callback_data": "menu"
                }
            ]])
        )
        return

    keyboard = variants(options)

    try:
        image_ids = db.get_product_images(product_id)
    except Exception:
        log.exception("Product image list failed: product_id=%s", product_id)
        image_ids = [str(product.get("image_file_id") or "").strip()]

    image_ids = [item for item in image_ids if item]
    
    image_ids = [item for item in image_ids if item]
    if image_ids:
        try:
            api.send_photo(
                chat,
                image_ids[0],
                caption,
                keyboard=keyboard
            )
            return
        except Exception:
            log.exception(
                "Product image display failed: product_id=%s",
                product_id
            )

    send(chat, caption, keyboard)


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
    try:
        quote = db.preview_cart_discount(user)
        if quote:
            if quote["item_discount"]:
                lines.append(f"تخفیف کالا: {money(quote['item_discount'])}")
            if quote["cart_discount"]:
                lines.append(f"تخفیف سبد: {money(quote['cart_discount'])}")
            if quote["discount_total"]:
                lines.append(f"مجموع تخفیف: {money(quote['discount_total'])}")
            if quote.get("code"):
                lines.append(f"کد تخفیف: {quote['code']}")
            lines.append(f"مبلغ کالاها پس از تخفیف: {money(quote['payable_subtotal'])}")
    except ValueError as exc:
        lines.append(f"\n⚠️ کد تخفیف: {exc}")
    except Exception:
        log.exception("Cart discount preview failed")
    send(chat, "\n".join(lines), cart_menu())


def start_checkout(user, chat):
    if not db.cart(user):
        send(chat, "سبد خرید شما خالی است.")
        return

    send(chat, "روش ارسال را انتخاب کنید:", shipping_menu())


# ==================================================
# پروفایل
# ==================================================

def customer_profile_menu():
    return inline([
        [{
            "text": "✏️ ویرایش اطلاعات",
            "callback_data": "profile_edit"
        }],
        [{
            "text": "🔙 بازگشت به منوی اصلی",
            "callback_data": "menu"
        }]
    ])


def show_customer_profile(user, chat):
    profile = db.get_customer_profile(user) or {}

    first_name = profile.get("first_name") or "ثبت نشده"
    last_name = profile.get("last_name") or "ثبت نشده"
    phone = profile.get("phone") or "ثبت نشده"
    national_id = profile.get("national_id") or ""

    if national_id:
        national_id = "*" * 6 + national_id[-4:]
    else:
        national_id = "ثبت نشده"

    text = (
        "👤 پروفایل مشتری\n\n"
        f"شناسه کاربری: {user}\n"
        f"نام: {first_name}\n"
        f"نام خانوادگی: {last_name}\n"
        f"شماره موبایل: {phone}\n"
        f"کد ملی: {national_id}\n\n"
        "برای تغییر اطلاعات از دکمه زیر استفاده کنید."
    )

    send(chat, text, customer_profile_menu())


def begin_profile_edit(user, chat):
    db.set_state(user, "profile_first_name", {})
    send(chat, "✏️ ویرایش پروفایل\n\nنام خود را وارد کنید:")


# ==================================================
# سفارش
# ==================================================

def begin_name(user, chat, shipping):
    db.set_state(user, "name", {"shipping": shipping})
    send(chat, "نام و نام خانوادگی گیرنده را وارد کنید:")


def process_customer_state(user, chat, message):
    state, payload = state_payload(user)
    text = (message.get("text") or "").strip()

    if not state:
        return False

    if state == "discount_code_input":
        if text.lower() == "/cancel":
            clear_state(user)
            show_cart(user, chat)
            return True
        try:
            db.set_cart_discount_code(user, text)
            quote = db.preview_cart_discount(user)
            if not quote or not quote.get("code"):
                raise ValueError("کد برای سبد فعلی قابل استفاده نیست.")
            clear_state(user)
            send(chat, f"کد تخفیف ثبت شد. مجموع تخفیف: {money(quote['discount_total'])}")
            show_cart(user, chat)
        except Exception as exc:
            db.remove_cart_discount_code(user)
            send(chat, f"کد تخفیف اعمال نشد: {exc} برای تلاش دوباره کد را بفرست یا /cancel را ارسال کن.")
        return True

    if state == "receipt":
        send(chat, "برای این مرحله باید تصویر رسید پرداخت را ارسال کنید.")
        return True

    if state == "support":
        if not text:
            send(chat, "لطفاً متن پیام پشتیبانی را ارسال کنید.")
            return True

        customer = db.get_customer_profile(user) or {}

        first_name = str(
            customer.get("first_name")
            or message.get("from", {}).get("first_name")
            or "-"
        ).strip()

        last_name = str(customer.get("last_name") or "").strip()
        phone = str(customer.get("phone") or "-").strip()
        full_name = f"{first_name} {last_name}".strip() or "-"

        support_text = (
            "🎧 پیام جدید پشتیبانی\n\n"
            f"👤 مشتری: {full_name}\n"
            f"🆔 شناسه: {user}\n"
            f"📱 شماره: {phone}\n\n"
            "💬 پیام مشتری:\n"
            f"{text}"
        )

        try:
            api.send(
                config.ADMIN_ID,
                support_text,
                inline([[{
                    "text": "💬 پاسخ به مشتری",
                    "callback_data": f"support_reply:{int(user)}"
                }]])
            )

            clear_state(user)

            send(
                chat,
                "✅ پیام شما برای مدیر فروشگاه ارسال شد.",
                main_menu()
            )

        except Exception:
            log.exception("Support delivery failed")
            send(chat, "❌ ارسال پیام پشتیبانی ناموفق بود.")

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

        return process_admin_state(
            user,
            chat,
            text,
            state,
            payload
        )

    # ----------------------------------------------
    # پروفایل
    # ----------------------------------------------

    if state == "profile_first_name":
        if len(text) < 2:
            send(chat, "نام معتبر وارد کنید.")
            return True

        payload["first_name"] = text
        db.set_state(user, "profile_last_name", payload)
        send(chat, "نام خانوادگی خود را وارد کنید:")
        return True

    if state == "profile_last_name":
        if len(text) < 2:
            send(chat, "نام خانوادگی معتبر وارد کنید.")
            return True

        payload["last_name"] = text
        db.set_state(user, "profile_national_id", payload)
        send(chat, "کد ملی ده‌رقمی خود را وارد کنید:")
        return True

    if state == "profile_national_id":
        national_id = normalize_digits(text).strip()

        if (
            len(national_id) != 10
            or not national_id.isascii()
            or not national_id.isdigit()
        ):
            send(chat, "کد ملی باید دقیقاً ۱۰ رقم باشد.")
            return True

        payload["national_id"] = national_id
        db.set_state(user, "profile_phone", payload)
        send(chat, "شماره موبایل خود را وارد کنید:")
        return True

    if state == "profile_phone":
        phone = normalize_digits(text)
        phone = phone.replace(" ", "").replace("-", "")

        if (
            len(phone) != 11
            or not phone.isascii()
            or not phone.isdigit()
            or not phone.startswith("09")
        ):
            send(chat, "شماره موبایل باید ۱۱ رقم باشد و با 09 شروع شود.")
            return True

        payload["phone"] = phone

        try:
            saved = db.save_customer_profile(
                user,
                payload["first_name"],
                payload["last_name"],
                payload["national_id"],
                payload["phone"]
            )

            if not saved:
                send(chat, "ذخیره اطلاعات انجام نشد.")
                return True

        except Exception:
            log.exception("Customer profile save failed")
            send(chat, "ذخیره پروفایل با خطا مواجه شد.")
            return True

        clear_state(user)

        send(chat, "✅ اطلاعات پروفایل با موفقیت ذخیره شد.")
        show_customer_profile(user, chat)
        return True

    # ----------------------------------------------
    # سفارش
    # ----------------------------------------------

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

        shipping_method = payload.get("shipping", "post")

        if shipping_method not in ("post", "tipax"):
            clear_state(user)
            send(chat, "روش ارسال نامعتبر است.")
            return True

        shipping_cost = get_shipping_cost(shipping_method)

        order_info = {
            "shipping_method": shipping_method,
            "recipient_name": payload["name"],
            "phone": payload["phone"],
            "postal_code": payload["postal_code"],
            "address": payload["address"],
            "shipping_cost": shipping_cost
        }

        try:
            order_id = db.create_order(user, order_info)
        except Exception as exc:
            log.exception("Order creation failed")
            send(chat, f"ثبت سفارش انجام نشد: {exc}")
            return True

        if not order_id:
            send(chat, "ثبت سفارش ناموفق بود.")
            return True

        saved_order = db.get_order(order_id) or {}
        total = safe_int(saved_order.get("total"))
        final_total = safe_int(saved_order.get("final_total"))
        shipping_cost = safe_int(saved_order.get("shipping_cost"))
        discount_total = safe_int(saved_order.get("discount_total"))
        shipping_discount = safe_int(saved_order.get("shipping_discount"))
        clear_state(user)
        db.set_state(user, "receipt", {"order_id": order_id})

        payment_info = db.get_setting("payment_info")

        if not payment_info:
            payment_info = config.PAYMENT_INFO

        shipping_title = (
            "پست پیشتاز"
            if shipping_method == "post"
            else "تیپاکس"
        )

        send(
            chat,
            f"✅ سفارش شما ثبت شد.\n"
            f"شماره سفارش: {order_id}\n"
            f"مبلغ کالاها قبل از تخفیف: {money(total)}\n"
            f"مجموع تخفیف: {money(discount_total)}\n"
            f"روش ارسال: {shipping_title}\n"
            f"هزینه ارسال پس از تخفیف: {money(max(0, shipping_cost - shipping_discount))}\n"
            f"مبلغ نهایی: {money(final_total)}\n\n"
            f"اطلاعات پرداخت:\n{payment_info}\n\n"
            "پس از پرداخت، تصویر رسید را همین‌جا ارسال کنید."
        )

        return True

    return False


# ==================================================
# سفارش‌های مدیریت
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
            f"گیرنده: {order.get('recipient_name') or '-'}\n"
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
# انتشار عمومی
# ==================================================

def _ensure_bot_starts_table():
    with db.connect() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS bot_starts(
                user_id INTEGER PRIMARY KEY,
                started_at TEXT DEFAULT CURRENT_TIMESTAMP,
                last_start_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)


def register_started_user(user_id):
    try:
        _ensure_bot_starts_table()

        with db.connect() as con:
            con.execute(
                """
                INSERT INTO bot_starts(user_id)
                VALUES (?)
                ON CONFLICT(user_id) DO UPDATE SET
                    last_start_at=CURRENT_TIMESTAMP
                """,
                (int(user_id),)
            )

        return True

    except Exception:
        log.exception("Bot start registration failed")
        return False


def broadcast_recipient_ids():
    _ensure_bot_starts_table()

    with db.connect() as con:
        rows = con.execute(
            """
            SELECT user_id
            FROM bot_starts
            WHERE user_id != ?
            ORDER BY user_id
            """,
            (int(config.ADMIN_ID),)
        ).fetchall()

    return [int(row["user_id"]) for row in rows]


def start_broadcast(user, chat):
    if not admin_required(user):
        send(chat, "دسترسی مدیریت معتبر نیست.")
        return

    recipients = broadcast_recipient_ids()

    if not recipients:
        send(
            chat,
            "هنوز کاربری برای دریافت پیام عمومی ثبت نشده است.",
            admin_home()
        )
        return

    set_admin_state(
        user,
        "admin_broadcast_photo",
        {"recipient_count": len(recipients)}
    )

    send(
        chat,
        "📢 انتشار پیام عمومی\n\n"
        "ابتدا تصویر پیام را ارسال کنید.\n"
        "بعد متن پیام را دریافت می‌کنم.\n\n"
        "برای لغو، /cancel را بفرستید."
    )


def show_broadcast_preview(user, chat, payload):
    photo_file_id = str(payload.get("photo_file_id") or "").strip()
    caption = str(payload.get("caption") or "").strip()

    if not photo_file_id:
        clear_state(user)
        send(chat, "تصویر پیدا نشد.", admin_home())
        return

    recipients = broadcast_recipient_ids()
    payload["recipient_count"] = len(recipients)

    set_admin_state(
        user,
        "admin_broadcast_confirm",
        payload
    )

    preview = (
        "📢 پیش‌نمایش پیام عمومی\n\n"
        f"👥 تعداد گیرندگان: {len(recipients)}\n\n"
        f"متن:\n{caption or '(بدون متن)'}"
    )

    try:
        api.send_photo(
            chat,
            photo_file_id,
            caption=preview,
            keyboard=inline([
[{
    "text": "✅ تأیید و ارسال برای همه",
    "callback_data": "broadcast_confirm",
    "style": "success"
}],
[{
    "text": "❌ لغو",
    "callback_data": "broadcast_cancel",
    "style": "danger"
}]
            ])
        )

    except Exception:
        log.exception("Broadcast preview failed")
        clear_state(user)
        send(chat, "نمایش پیش‌نمایش ناموفق بود.", admin_home())


def execute_broadcast(user, chat, payload):
    photo_file_id = str(payload.get("photo_file_id") or "").strip()
    caption = str(payload.get("caption") or "").strip()

    recipients = broadcast_recipient_ids()

    success = 0
    failed = 0

    send(
        chat,
        f"⏳ ارسال شروع شد...\n\nتعداد گیرندگان: {len(recipients)}"
    )

    for recipient_id in recipients:
        try:
            api.send_photo(
                recipient_id,
                photo_file_id,
                caption=caption
            )
            success += 1
        except Exception:
            failed += 1

    clear_state(user)

    db.admin_log(
        user,
        "broadcast",
        f"total={len(recipients)};success={success};failed={failed}"
    )

    send(
        chat,
        "📢 انتشار تمام شد.\n\n"
        f"👥 گیرندگان: {len(recipients)}\n"
        f"✅ موفق: {success}\n"
        f"❌ ناموفق: {failed}",
        admin_home()
    )


# ==================================================
# عکس‌ها
# ==================================================

def process_photo(user, chat, message):
    if not user or not chat:
        return

    state, payload = state_payload(user)

    if state == "admin_campaign_studio_wait_image":
        if not admin_required(user):
            clear_state(user)
            send(chat, "نشست مدیریت معتبر نیست.")
            return
        photos = message.get("photo") or []
        if not photos:
            send(chat, "لطفاً تصویر را به‌صورت عکس ارسال کن، نه فایل متنی.")
            return
        file_id = str(photos[-1].get("file_id") or "").strip()
        if not file_id:
            send(chat, "شناسه تصویر معتبر نیست؛ دوباره ارسال کن.")
            return
        current = db.get_campaign_studio_items(payload.get("campaign_id")) or {}
        current_items = current.get("items") or []
        index = max(0, min(int(payload.get("index", 0)), len(current_items) - 1)) if current_items else -1
        if index < 0:
            send(chat, "محصول انتخاب‌شده دیگر در کمپین موجود نیست.")
            return
        if not db.save_campaign_studio_asset(payload.get("campaign_id"), current_items[index], file_id):
            send(chat, "این محصول قبلاً منتشر شده و تصویر آن در صف قابل جایگزینی نیست.")
            return
        payload["custom_image_file_id"] = file_id
        db.set_state(user, "admin_campaign_studio", payload)
        send(chat, "✅ تصویر در صف دائمی جشنواره ذخیره شد. پیش‌نمایش و اطلاعات انتشار:")
        send_campaign_studio_preview(user, chat, payload)
        return

    if state == "admin_product_intake_collect":
        if not admin_required(user):
            clear_state(user)
            send(chat, "نشست مدیریت معتبر نیست.")
            return

        photos = message.get("photo") or []
        if not photos:
            send(chat, "تصویر معتبر دریافت نشد.")
            return

        file_id = str(photos[-1].get("file_id") or "").strip()
        if not file_id:
            send(chat, "شناسه تصویر معتبر نیست.")
            return

        images = payload.setdefault("images", [])
        if file_id not in images:
            if len(images) >= 10:
                send(chat, "حداکثر ۱۰ تصویر برای هر محصول پذیرفته می‌شود.")
                return
            images.append(file_id)

        incoming_caption = message.get("caption")
        if not payload.get("caption") and incoming_caption is not None:
            payload["caption"] = str(incoming_caption)

        if len(images) == 1 and not payload.get("caption"):
            send(chat, "عکس اول باید همراه کپشن اصلی محصول باشد. این عکس ثبت نشد؛ دوباره همراه کپشن بفرست.")
            images.clear()
            return

        set_admin_state(user, "admin_product_intake_collect", payload)
        send(chat, f"✅ تصویر {len(images)} دریافت شد. عکس‌های دیگر را بفرست یا «پایان تصاویر» را ارسال کن.")
        return

    if state == "support":
        photos = message.get("photo") or []

        if not photos:
            send(chat, "عکس معتبر دریافت نشد.")
            return

        file_id = photos[-1].get("file_id")

        customer = db.get_customer_profile(user) or {}

        full_name = (
            f"{customer.get('first_name') or '-'} "
            f"{customer.get('last_name') or ''}"
        ).strip()

        try:
            api.send_photo(
                config.ADMIN_ID,
                file_id,
                caption=(
                    "🎧 پیام تصویری جدید پشتیبانی\n\n"
                    f"👤 مشتری: {full_name}\n"
                    f"🆔 شناسه: {user}\n"
                    f"📱 شماره: {customer.get('phone') or '-'}"
                ),
                keyboard=inline([[{
                    "text": "💬 پاسخ به مشتری",
                    "callback_data": f"support_reply:{int(user)}"
                }]])
            )

            clear_state(user)

            send(
                chat,
                "✅ تصویر شما برای مدیر فروشگاه ارسال شد.",
                main_menu()
            )

        except Exception:
            log.exception("Support photo delivery failed")
            send(chat, "❌ ارسال تصویر ناموفق بود.")

        return

    if state == "admin_broadcast_photo":
        if not admin_required(user):
            clear_state(user)
            send(chat, "نشست مدیریت معتبر نیست.")
            return

        photos = message.get("photo") or []

        if not photos:
            send(chat, "تصویر معتبر ارسال کنید.")
            return

        file_id = photos[-1].get("file_id")

        payload["photo_file_id"] = file_id

        db.set_state(
            user,
            "admin_broadcast_caption",
            payload
        )

        send(
            chat,
            "📝 متن پیام را ارسال کنید.\n\n"
            "برای پیام بدون متن، - بفرستید."
        )

        return

    # ----------------------------------------------
    # عکس محصول
    # ----------------------------------------------

    if state == "admin_add_photo":
        if not admin_required(user):
            clear_state(user)
            send(chat, "نشست مدیریت معتبر نیست.")
            return

        photos = message.get("photo") or []

        if not photos:
            send(chat, "عکس محصول را ارسال کنید.")
            return

        file_id = photos[-1].get("file_id")

        try:
            product_id = db.add_product(
                payload["title"],
                payload["variant"],
                payload["price"],
                payload["stock"],
                payload.get("description", ""),
                category=payload.get("category", "other"),
                attributes=payload.get("attributes", {})
            )

            db.update_product(
                product_id,
                image_file_id=file_id
            )

            variant_id = payload.get("variant_id")

            if variant_id and payload.get("variant_attributes"):
                db.update_variant(
                    variant_id,
                    attributes=payload["variant_attributes"]
                )

        except TypeError:
            # سازگاری با db.py قدیمی
            try:
                product_id = db.add_product(
                    payload["title"],
                    payload["variant"],
                    payload["price"],
                    payload["stock"],
                    payload.get("description", "")
                )

                db.update_product(
                    product_id,
                    image_file_id=file_id
                )

            except Exception:
                log.exception("Legacy product creation failed")
                send(chat, "ثبت محصول ناموفق بود.")
                return

        except Exception:
            log.exception("Product creation failed")
            send(chat, "ثبت محصول ناموفق بود.")
            return

        clear_state(user)

        db.admin_log(
            user,
            "add_product",
            f"product_id={product_id}"
        )

        send(
            chat,
            "✅ محصول با همه مشخصات ثبت شد.\n\n"
            "حالا می‌توانید آن را از مدیریت محصولات منتشر کنید.",
            admin_home()
        )

        return

    # ----------------------------------------------
    # رسید
    # ----------------------------------------------

    if state != "receipt":
        return

    order_id = payload.get("order_id")

    if not order_id:
        clear_state(user)
        send(chat, "اطلاعات سفارش ناقص است.")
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
        send(chat, "وضعیت پرداخت قبلاً مشخص شده است.")
        return

    file_id = photos[-1].get("file_id")

    try:
        saved = db.submit_receipt(
            order_id,
            user,
            file_id
        )
    except Exception:
        log.exception("Receipt save failed")
        send(chat, "ذخیره رسید ناموفق بود.")
        return

    if not saved:
        send(chat, "ثبت رسید انجام نشد.")
        return

    try:
        order_items = db.get_order_items(order_id)
    except Exception:
        log.exception("Order items lookup failed: order_id=%s", order_id)
        order_items = []

    item_sections = []
    for index, item in enumerate(order_items, 1):
        title = str(item.get("product_title") or "محصول").strip()
        variant = str(item.get("variant_title") or "").strip()
        quantity = max(1, safe_int(item.get("quantity"), 1))
        unit_price = safe_int(item.get("unit_price"))
        line_total = safe_int(item.get("line_total"))

        product_attributes = pretty_attributes(
            item.get("product_attributes")
        )
        variant_attributes = pretty_attributes(
            item.get("variant_attributes")
        )

        section = [
            f"{index}. {title}",
            f"تنوع انتخاب‌شده: {variant or '-'}",
            f"تعداد: {quantity}",
            f"قیمت واحد: {money(unit_price)}",
            f"جمع این کالا: {money(line_total)}",
        ]

        if product_attributes:
            section.append("مشخصات کالا:\n" + product_attributes)

        if variant_attributes:
            section.append("مشخصات تنوع:\n" + variant_attributes)

        item_sections.append("\n".join(section))

    if item_sections:
        items_text = "\n\n".join(item_sections)
    else:
        items_text = "اطلاعات اقلام این سفارش در دیتابیس پیدا نشد."
        log.error("No order_items found for order_id=%s", order_id)

    shipping_methods = {
        "post": "پست پیشتاز",
        "tipax": "تیپاکس",
    }
    shipping_title = shipping_methods.get(
        str(order.get("shipping_method") or ""),
        order.get("shipping_method") or "-"
    )

    admin_details = (
        f"🧾 رسید پرداخت جدید\n"
        f"شماره سفارش: {order_id}\n"
        f"شناسه مشتری: {user}\n"
        f"وضعیت پرداخت: در انتظار تأیید مدیر\n\n"
        f"🛍 اقلام سفارش:\n{items_text}\n\n"
        f"💰 مبلغ کالاها: {money(order.get('total'))}\n"
        f"🚚 روش ارسال: {shipping_title}\n"
        f"هزینه ارسال: {money(order.get('shipping_cost'))}\n"
        f"مبلغ نهایی: {money(order.get('final_total') or order.get('total'))}\n\n"
        f"👤 اطلاعات مشتری:\n"
        f"گیرنده: {order.get('recipient_name') or '-'}\n"
        f"تلفن: {order.get('phone') or '-'}\n"
        f"کد پستی: {order.get('postal_code') or '-'}\n"
        f"نشانی: {order.get('address') or '-'}"
    )

    # متن سفارش مستقل از عکس ارسال می‌شود تا کپشن باعث حذف مشخصات نشود.
    remaining_text = admin_details
    first_message = True
    while remaining_text:
        if len(remaining_text) <= 3500:
            chunk = remaining_text
            remaining_text = ""
        else:
            split_at = remaining_text.rfind("\n", 0, 3500)
            if split_at < 1500:
                split_at = 3500
            chunk = remaining_text[:split_at]
            remaining_text = remaining_text[split_at:].lstrip("\n")

        try:
            send(
                config.ADMIN_ID,
                chunk,
                admin_order_menu(order_id) if first_message else None
            )
        except Exception:
            log.exception(
                "Receipt details notification failed: order_id=%s",
                order_id
            )
            break

        first_message = False

    try:
        api.send_photo(
            config.ADMIN_ID,
            file_id,
            caption=f"تصویر رسید پرداخت سفارش #{order_id}"
        )
    except Exception:
        log.exception(
            "Receipt photo notification failed: order_id=%s",
            order_id
        )

    for item in order_items:
        product_id = item.get("product_id")
        if not product_id:
            continue

        try:
            image_ids = db.get_product_images(product_id)
            image_id = next(
                (
                    str(value).strip()
                    for value in image_ids
                    if str(value).strip()
                ),
                ""
            )

            if not image_id:
                log.warning(
                    "No product image for order_id=%s product_id=%s",
                    order_id,
                    product_id
                )
                continue

            product_title = str(
                item.get("product_title") or "محصول"
            ).strip()
            variant_title = str(
                item.get("variant_title") or "-"
            ).strip()
            quantity = safe_int(item.get("quantity"), 1)

            product_caption = (
                f"🛍 محصول سفارش #{order_id}\n"
                f"نام: {product_title}\n"
                f"تنوع: {variant_title}\n"
                f"تعداد: {quantity}"
            )

            api.send_photo(
                config.ADMIN_ID,
                image_id,
                caption=product_caption
            )

        except Exception:
            log.exception(
                "Order product image notification failed: order_id=%s product_id=%s",
                order_id,
                product_id
            )

    clear_state(user)

    send(
        chat,
        "✅ رسید شما ثبت شد و برای بررسی مدیر ارسال شد.",
        main_menu()
    )


# ==================================================
# ورود مدیریت
# ==================================================

def begin_admin_login(user, chat):
    if not config.ADMIN_PASSWORD_HASH:
        send(chat, "رمز مدیریت تنظیم نشده است.")
        return

    security = db.admin_security(user)

    locked_until = safe_int(
        security.get("locked_until")
    )

    if locked_until > time.time():
        send(
            chat,
            f"ورود موقتاً قفل است. "
            f"{int(locked_until - time.time())} ثانیه باقی مانده."
        )
        return

    db.set_state(user, "admin_pin", {})

    send(chat, "رمز شش‌رقمی مدیریت را وارد کنید:")


def verify_pin(user, chat, text):
    if safe_int(user) != safe_int(config.ADMIN_ID):
        clear_state(user)
        send(chat, "شما اجازه دسترسی به مدیریت را ندارید.")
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
            send(chat, "ورود برای ۲۰ دقیقه قفل شد.")
        else:
            send(
                chat,
                f"رمز باید شش رقم باشد. "
                f"تلاش: {security.get('attempts', 0)}/3"
            )

        return

    try:
        valid = verify_admin_hash(
            normalized,
            config.ADMIN_PASSWORD_HASH
        )

    except Exception:
        clear_state(user)
        send(chat, "تنظیمات رمز مدیریت معتبر نیست.")
        return

    if not valid:
        security = db.failed_admin_login(user)

        if security.get("locked"):
            clear_state(user)
            send(chat, "تلاش‌های ناموفق زیاد شد. ورود قفل شد.")
        else:
            send(
                chat,
                f"رمز اشتباه است. "
                f"تلاش: {security.get('attempts', 0)}/3"
            )

        return

    db.admin_login_ok(user)
    clear_state(user)

    db.admin_log(
        user,
        "admin_login",
        "ورود موفق"
    )

    send(chat, "✅ ورود موفق بود.", admin_home())


# ==================================================
# مدیریت محصولات
# ==================================================

def show_admin_out_of_stock_variants(chat, page=0):
    """Show active product variants with zero effective stock."""
    page = max(0, int(page or 0))
    page_size = 8
    report = db.get_out_of_stock_variants(page=page, page_size=page_size)
    items = report["items"]
    total = report["total"]
    pages = report["pages"]

    if total <= 0:
        send(
            chat,
            "✅ هیچ تنوع فعالِ بدون موجودی پیدا نشد.\n\n"
            "همه تنوع‌های فعال محصولات، موجودی قابل فروش دارند.",
            inline([[{"text": "🔙 بازگشت به مدیریت محصولات", "callback_data": "admin_products"}]])
        )
        return

    rows = []
    for item in items:
        title = str(item.get("product_title") or "محصول")[:24]
        variant = str(item.get("variant_title") or "تنوع")[:20]
        rows.append([{
            "text": f"📦 {title} | {variant} · #{item['variant_id']}",
            "callback_data": f"admin_variant:{item['variant_id']}"
        }])

    nav = []
    if page > 0:
        nav.append({"text": "⬅️ قبلی", "callback_data": f"admin_out_stock:{page - 1}"})
    if page + 1 < pages:
        nav.append({"text": "بعدی ➡️", "callback_data": f"admin_out_stock:{page + 1}"})
    if nav:
        rows.append(nav)
    rows.append([{"text": "🔄 تازه‌سازی گزارش", "callback_data": f"admin_out_stock:{page}"}])
    rows.append([{"text": "🔙 بازگشت به مدیریت محصولات", "callback_data": "admin_products"}])

    start = page * page_size + 1
    end = min(start + len(items) - 1, total)
    send(
        chat,
        "📭 گزارش تنوع‌های ناموجود\n\n"
        f"تعداد تنوع‌های فعال بدون موجودی: {total}\n"
        f"نمایش {start} تا {end} از {total}\n\n"
        "برای اصلاح، روی هر تنوع بزن؛ سپس «تغییر موجودی» را انتخاب کن. "
        "این گزارش فقط موارد را شناسایی می‌کند و موجودی را خودکار تغییر نمی‌دهد.",
        inline(rows)
    )



def show_admin_missing_cost_variants(chat, page=0):
    """Show active variants with missing direct or bundle-component purchase cost."""
    page = max(0, int(page or 0))
    page_size = 8
    report = db.get_missing_cost_variants(page=page, page_size=page_size)
    items, total, pages = report["items"], report["total"], report["pages"]
    if total <= 0:
        send(
            chat,
            "هیچ تنوع فعالی با قیمت خرید نامشخص پیدا نشد.",
            inline([[{"text": "بازگشت به مدیریت محصولات", "callback_data": "admin_products"}]])
        )
        return
    rows = []
    for item in items:
        title = str(item.get("product_title") or "محصول")[:22]
        variant = str(item.get("variant_title") or "تنوع")[:18]
        suffix = " · جزء ست" if item.get("usage_note") else ""
        rows.append([{
            "text": "📥 {} | {} · #{}{}".format(title, variant, item["variant_id"], suffix),
            "callback_data": "admin_variant:{}".format(item["variant_id"])
        }])
    nav = []
    if page > 0:
        nav.append({"text": "قبلی", "callback_data": "admin_missing_cost:{}".format(page - 1)})
    if page + 1 < pages:
        nav.append({"text": "بعدی", "callback_data": "admin_missing_cost:{}".format(page + 1)})
    if nav:
        rows.append(nav)
    rows.append([{"text": "تازه‌سازی گزارش", "callback_data": "admin_missing_cost:{}".format(page)}])
    rows.append([{"text": "بازگشت به مدیریت محصولات", "callback_data": "admin_products"}])
    start = page * page_size + 1
    end = min(start + len(items) - 1, total)
    send(
        chat,
        "گزارش تنوع‌های بدون قیمت خرید\n\n"
        "تعداد موارد: {}\nنمایش {} تا {} از {}\n\n"
        "روی هر مورد بزن و «ثبت قیمت خرید» را انتخاب کن. "
        "برای اجزای ست، قیمت خرید باید روی خود تنوع جزء ثبت شود. "
        "این گزارش هیچ قیمتی را خودکار تغییر نمی‌دهد.".format(total, start, end, total),
        inline(rows)
    )


def show_admin_products(chat):
    products = db.list_products(active_only=False)

    if not products:
        send(chat, "محصولی ثبت نشده است.", admin_home())
        return

    rows = [[{"text": "📭 گزارش تنوع‌های ناموجود", "callback_data": "admin_out_stock:0"}], [{"text": "📥 گزارش تنوع‌های بدون قیمت خرید", "callback_data": "admin_missing_cost:0"}]]

    for product in products:
        status = "فعال" if product.get("active") else "غیرفعال"
        category = product_category(product)

        rows.append([{
            "text": (
                f"{category} | "
                f"{product['title']} | "
                f"{status}"
            ),
            "callback_data": f"admin_product:{product['id']}"
        }])

    rows.append([{
        "text": "🔙 بازگشت",
        "callback_data": "admin_home"
    }])

    send(
        chat,
        "📦 مدیریت محصولات\n\n"
        "محصول موردنظر را انتخاب کنید:",
        inline(rows)
    )


def show_admin_product(chat, product_id):
    product = db.get_product(product_id)
    if not product:
        send(chat, "محصول پیدا نشد.", inline([[{"text":"🔙 فهرست محصولات","callback_data":"admin_products"}]]))
        return

    status = "فعال" if product.get("active") else "غیرفعال"
    attrs = product_attributes_text(product)
    description = str(product.get("description") or "").strip() or "ثبت نشده"

    text = (
        f"📦 {product['title']}\n"
        f"دسته‌بندی: {product_category(product)} | وضعیت: {status}\n\n"
        f"توضیحات: {description}\n\n"
        f"{attrs or 'ویژگی خاصی ثبت نشده است.'}\n\n"
        "عملیات موردنظر را انتخاب کن:"
    )
    toggle_label = "🔴 غیرفعال کردن محصول" if product.get("active") else "🟢 فعال کردن محصول"
    menu = inline([
        [{"text":"📣 انتشار در کانال","callback_data":f"publish_product:{product_id}"}],
        [{"text":"✏️ ویرایش مشخصات اصلی","callback_data":f"edit_product:{product_id}"}],
        [{"text":"📋 ویرایش ویژگی‌های محصول","callback_data":f"edit_product_attrs:{product_id}"}],
        [{"text":"🧩 مدیریت تنوع‌ها، قیمت و موجودی","callback_data":f"edit_variants:{product_id}"}],
        [{"text":"🛡 تنظیم کف سود محصول","callback_data":f"product_profit:{product_id}"}],
        [{"text":toggle_label,"callback_data":f"toggle_product:{product_id}"}],
        [{"text":"🔙 فهرست محصولات","callback_data":"admin_products"}],
    ])
    send(chat, text, menu)



def publish_product_to_channel(user, chat, product_id):
    product = db.get_product(product_id)

    if not product:
        send(chat, "محصول پیدا نشد.")
        return

    if not product.get("active"):
        send(chat, "محصول غیرفعال است.")
        return

    try:
        image_ids = db.get_product_images(product_id)
    except Exception:
        log.exception("Product images lookup failed")
        image_ids = [str(product.get("image_file_id") or "").strip()]

    image_ids = [
        str(item).strip()
        for item in image_ids
        if str(item).strip()
    ]

    if not image_ids:
        send(chat, "برای محصول تصویری ثبت نشده است.")
        return

    options = db.get_variants(product_id, active_only=True)
    if not options:
        send(chat, "محصول تنوع فعال ندارد.")
        return

    bot_username = str(
        getattr(config, "BOT_USERNAME", "")
    ).strip().lstrip("@")

    if not bot_username:
        send(chat, "BOT_USERNAME در config.py تنظیم نشده است.")
        return

    product_url = (
        f"https://ble.ir/{bot_username}"
        f"?start=product_{int(product_id)}"
    )

    keyboard = inline([[
        {"text": "🛒 خرید", "url": product_url}
    ]])

    original_caption = str(
        product.get("original_caption")
        or product.get("description")
        or ""
    )

    try:
        # ساخت آلبوم تصاویر
        api.send_photo(
    config.CHANNEL_ID,
    image_ids[0],
    original_caption,
    keyboard
)

    except Exception:
        log.exception("Channel album publication failed")
        send(
            chat,
            "انتشار آلبوم ناموفق بود. قبل از تلاش دوباره کانال را بررسی کن."
        )
        return

    db.admin_log(
        user,
        "publish_product",
        f"product_id={product_id}"
    )

    send(chat, "✅ آلبوم تصاویر محصول منتشر شد.")



def show_admin_variants(chat, product_id):
    options = db.get_variants(product_id, active_only=False)
    rows = []
    lines = ["🧩 تنوع‌های محصول", ""]

    if not options:
        lines.append("هنوز تنوعی ثبت نشده است. برای شروع، یک تنوع اضافه کن.")
    else:
        for item in options:
            status = "فعال" if item.get("active") else "غیرفعال"
            lines.append(
                f"• {item['title']} | {money(item['price'])} | موجودی {item['stock']} | {status}"
            )
            rows.append([{
                "text": f"🔎 مدیریت {item['title']}",
                "callback_data": f"admin_variant:{item['id']}"
            }])

    rows.append([{"text":"➕ افزودن تنوع","callback_data":f"add_variant:{product_id}"}])
    rows.append([{"text":"🔙 بازگشت به محصول","callback_data":f"admin_product:{product_id}"}])
    send(chat, "\n".join(lines), inline(rows))


def show_admin_variant(chat, variant_id):
    item = db.get_variant(variant_id)

    if not item:
        send(chat, "تنوع پیدا نشد.")
        return

    attrs = variant_attributes_text(item)

    text = (
        f"🧩 {item['title']}\n\n"
        f"💰 قیمت: {money(item['price'])}\n"
        f"📦 موجودی: {item['stock']}\n"
        f"📌 وضعیت: {'فعال' if item.get('active') else 'غیرفعال'}\n"
    )

    if attrs:
        text += f"\n📋 ویژگی‌های تنوع:\n{attrs}"

    send(
        chat,
        text,
        inline([
            [{
                "text": "✏️ تغییر نام",
                "callback_data": f"variant_title:{variant_id}"
            }],
            [{
                "text": "💰 تغییر قیمت",
                "callback_data": f"variant_price:{variant_id}"
            }],
            [{
                "text": "📥 ثبت قیمت خرید",
                "callback_data": f"variant_cost_price:{variant_id}"
            }],
            [{
                "text": "📦 تغییر موجودی",
                "callback_data": f"variant_stock:{variant_id}"
            }],
            [{
                "text": "🎨 تغییر ویژگی‌ها",
                "callback_data": f"variant_attrs:{variant_id}"
            }],
            [{
                "text": "🔙 بازگشت به تنوع‌های محصول",
                "callback_data": f"edit_variants:{item['product_id']}"
            }]
        ])
    )


# ==================================================
# تنظیمات ارسال
# ==================================================

def get_shipping_cost(method):
    if method not in ("post", "tipax"):
        return 0

    raw = db.get_setting(
        f"shipping_cost_{method}"
    )

    if raw is None:
        return 0

    normalized = normalize_digits(
        str(raw)
    ).strip()

    if not normalized.isascii() or not normalized.isdigit():
        return 0

    return int(normalized)


def show_shipping_settings(chat):
    post_cost = get_shipping_cost("post")
    tipax_cost = get_shipping_cost("tipax")

    send(
        chat,
        "🚚 تنظیمات ارسال\n\n"
        f"📮 پست پیشتاز: {money(post_cost)}\n"
        f"📦 تیپاکس: {money(tipax_cost)}",
        inline([
            [{
                "text": "✏️ تغییر هزینه پست",
                "callback_data": "shipping_edit:post"
            }],
            [{
                "text": "✏️ تغییر هزینه تیپاکس",
                "callback_data": "shipping_edit:tipax"
            }],
            [{
                "text": "🔙 بازگشت",
                "callback_data": "admin_home"
            }]
        ])
    )


# ==================================================
# مراحل مدیریت
# ==================================================

def process_admin_state(user, chat, text, state, payload):
    if not admin_required(user):
        clear_state(user)
        send(chat, "نشست مدیریت منقضی شده است.")
        return True


    if state == "admin_channel_title":
        value = text.strip()
        if not 1 <= len(value) <= 128:
            send(chat, "نام کانال باید بین ۱ تا ۱۲۸ نویسه باشد.")
            return True
        try:
            api.set_chat_title(config.CHANNEL_ID, value)
            db.admin_log(user, "channel_title_update", "عنوان کانال تغییر کرد")
            clear_state(user)
            send(chat, "✅ نام کانال تغییر کرد.", inline([[{"text": "🔙 مدیریت کانال", "callback_data": "channel_menu"}]]))
        except Exception as exc:
            log.exception("Channel title update failed")
            send(chat, f"❌ تغییر نام کانال ناموفق بود.\n{str(exc)[:180]}")
        return True

    if state == "admin_channel_description":
        value = "" if text.strip() == "-" else text.strip()
        if len(value) > 255:
            send(chat, "توضیحات کانال نباید بیشتر از ۲۵۵ نویسه باشد.")
            return True
        try:
            api.set_chat_description(config.CHANNEL_ID, value)
            db.admin_log(user, "channel_description_update", "توضیحات کانال تغییر کرد")
            clear_state(user)
            send(chat, "✅ توضیحات کانال تغییر کرد.", inline([[{"text": "🔙 مدیریت کانال", "callback_data": "channel_menu"}]]))
        except Exception as exc:
            log.exception("Channel description update failed")
            send(chat, f"❌ تغییر توضیحات کانال ناموفق بود.\n{str(exc)[:180]}")
        return True

    if state in ("admin_channel_pin_id", "admin_channel_delete_id", "admin_channel_edit_id"):
        raw = normalize_digits(text).strip()
        if not raw.isdigit() or int(raw) <= 0:
            send(chat, "شناسه پیام باید یک عدد صحیح مثبت باشد.")
            return True
        message_id = int(raw)
        if state == "admin_channel_edit_id":
            set_admin_state(user, "admin_channel_edit_text", {"message_id": message_id})
            send(chat, "متن جدید پیام را ارسال کن (حداکثر ۴۰۹۶ نویسه):")
            return True
        try:
            if state == "admin_channel_pin_id":
                api.pin_chat_message(config.CHANNEL_ID, message_id)
                db.admin_log(user, "channel_pin", f"message_id={message_id}")
                clear_state(user)
                send(chat, "✅ پیام سنجاق شد.", inline([[{"text": "🔙 مدیریت کانال", "callback_data": "channel_menu"}]]))
            else:
                set_admin_state(user, "admin_channel_delete_confirm", {"message_id": message_id})
                send(chat, f"⚠️ پیام شماره {message_id} از کانال حذف شود؟ این عملیات قابل بازگشت نیست.",
                     inline([[{"text": "🗑 بله، حذف شود", "callback_data": "channel_delete_confirm"}],
                             [{"text": "↩️ انصراف", "callback_data": "channel_delete_cancel"}]]))
        except Exception as exc:
            log.exception("Channel message operation failed")
            send(chat, f"❌ عملیات روی پیام انجام نشد. شناسه و دسترسی ربات را بررسی کن.\n{str(exc)[:180]}")
        return True

    if state == "admin_channel_edit_text":
        message_id = safe_int(payload.get("message_id"))
        if not message_id:
            clear_state(user)
            send(chat, "شناسه پیام معتبر نیست.")
            return True
        try:
            api.edit_message(config.CHANNEL_ID, message_id, text)
            db.admin_log(user, "channel_message_edit", f"message_id={message_id}")
            clear_state(user)
            send(chat, "✅ متن پیام ویرایش شد.", inline([[{"text": "🔙 مدیریت کانال", "callback_data": "channel_menu"}]]))
        except Exception as exc:
            log.exception("Channel message edit failed")
            send(chat, f"❌ ویرایش پیام انجام نشد.\n{str(exc)[:180]}")
        return True

    if state == "admin_discount_profit_min_amount":
        raw = normalize_digits(text).replace(",", "").strip()
        if not raw.isdigit():
            send(chat, "حداقل سود مبلغی باید عدد صحیح نامنفی و به تومان باشد.")
            return True
        payload["min_profit_amount"] = int(raw)
        db.set_state(user, "admin_discount_profit_margin", payload)
        send(chat, "حداقل حاشیه سود را به درصد وارد کن؛ مثلاً ۱۰ یعنی ۱۰٪. عددی از ۰ تا کمتر از ۱۰۰.")
        return True

    if state == "admin_discount_profit_margin":
        try:
            margin = float(normalize_digits(text).replace(",", ".").strip())
            if margin < 0 or margin >= 100:
                raise ValueError("حاشیه سود باید از ۰ تا کمتر از ۱۰۰ درصد باشد.")
            payload["min_margin_bps"] = int(round(margin * 100))
            db.set_state(user, "admin_discount_profit_confirm", payload)
            send(chat,
                 f"پیش‌نمایش کف سود فروشگاه\n\nحداقل سود مبلغی: {money(payload['min_profit_amount'])}\n"
                 f"حداقل حاشیه سود: {margin:g}٪\n\nذخیره شود؟",
                 inline([[{"text": "✅ تأیید و ذخیره", "callback_data": "discount_profit_confirm", "style": "success"}],
                         [{"text": "❌ لغو", "callback_data": "discount_profit_cancel", "style": "danger"}]]))
        except Exception as exc:
            send(chat, f"{exc}\nدرصد را دوباره وارد کن.")
        return True

    if state == "admin_discount_profit_confirm":
        send(chat, "برای ذخیره از دکمه تأیید استفاده کن.")
        return True

    if state == "admin_product_profit_min_amount":
        raw = normalize_digits(text).replace(",", "").strip()
        if not raw.isdigit():
            send(chat, "حداقل سود مبلغی باید عدد صحیح نامنفی و به تومان باشد.")
            return True
        payload["min_profit_amount"] = int(raw)
        db.set_state(user, "admin_product_profit_margin", payload)
        send(chat, "حداقل حاشیه سود اختصاصی محصول را به درصد وارد کن؛ مثلاً ۱۰ یعنی ۱۰٪. عددی از ۰ تا کمتر از ۱۰۰.")
        return True

    if state == "admin_product_profit_margin":
        try:
            margin = float(normalize_digits(text).replace(",", ".").strip())
            if margin < 0 or margin >= 100:
                raise ValueError("حاشیه سود باید از ۰ تا کمتر از ۱۰۰ درصد باشد.")
            payload["min_margin_bps"] = int(round(margin * 100))
            db.set_state(user, "admin_product_profit_confirm", payload)
            send(chat,
                 f"پیش‌نمایش کف سود محصول\n\nحداقل سود مبلغی: {money(payload['min_profit_amount'])}\n"
                 f"حداقل حاشیه سود: {margin:g}٪\n\nذخیره شود؟",
                 inline([[{"text": "✅ تأیید و ذخیره", "callback_data": "product_profit_confirm", "style": "success"}],
                         [{"text": "❌ لغو", "callback_data": "product_profit_cancel", "style": "danger"}]]))
        except Exception as exc:
            send(chat, f"{exc}\nدرصد را دوباره وارد کن.")
        return True

    if state == "admin_product_profit_confirm":
        send(chat, "برای ذخیره از دکمه تأیید استفاده کن.")
        return True

    if state == "admin_cost_price_import":
        if text.strip().lower() == "/cancel":
            clear_state(user)
            send(chat, "ورود قیمت‌ها لغو شد.", admin_home())
            return True
        rows=[]
        try:
            for line in text.splitlines():
                line=line.strip()
                if not line:
                    continue
                parts=[x.strip() for x in re.split(r"[,;\t]",line, maxsplit=1)]
                if len(parts)<2:
                    raise ValueError("هر ردیف باید دو ستون شناسه و قیمت خرید داشته باشد.")
                left=normalize_digits(parts[0]).strip()
                right=normalize_digits(parts[1]).replace(",","").strip()
                if not left.isdigit() or not right.isdigit():
                    if not rows and ("شناسه" in parts[0] or "id" in parts[0].lower()):
                        continue
                    raise ValueError("شناسه و قیمت باید عدد صحیح باشند.")
                rows.append((int(left),int(right)))
            count=db.import_variant_cost_prices(rows,user)
            clear_state(user)
            send(chat,f"ورود گروهی قیمت خرید با موفقیت انجام شد. تعداد ردیف: {count}",admin_home())
        except Exception as exc:
            send(chat,f"ورود انجام نشد و هیچ تغییری ثبت نشد: {exc}\nاطلاعات را اصلاح و دوباره ارسال کن یا /cancel را بفرست.")
        return True

    if state == "admin_discount_campaign_edit_title":
        value = text.strip()
        if value != ".":
            if len(value) < 3:
                send(chat, "نام کمپین باید حداقل سه نویسه باشد. دوباره بفرست یا /cancel را بزن.")
                return True
            payload["edit_title"] = value
        db.set_state(user, "admin_discount_campaign_edit_start", payload)
        send(chat, "تاریخ شروع جدید را به‌شکل ۱۴۰۵/۰۹/۲۸ بفرست. «.» یعنی حفظ فعلی و «-» یعنی بدون محدودیت.")
        return True

    if state == "admin_discount_campaign_edit_start":
        try:
            payload["edit_starts_at"] = payload.get("original_starts_at", "") if text.strip() == "." else parse_jalali_campaign_date(text)
            db.set_state(user, "admin_discount_campaign_edit_end", payload)
            send(chat, "تاریخ پایان جدید را به‌شکل ۱۴۰۵/۱۰/۰۵ بفرست. «.» یعنی حفظ فعلی و «-» یعنی بدون محدودیت.")
        except Exception as exc:
            send(chat, f"{exc}\nتاریخ شروع را دوباره بفرست.")
        return True

    if state == "admin_discount_campaign_edit_end":
        try:
            payload["edit_ends_at"] = payload.get("original_ends_at", "") if text.strip() == "." else parse_jalali_campaign_date(text, end_exclusive=True)
            if payload.get("edit_starts_at") and payload.get("edit_ends_at") and payload["edit_ends_at"] <= payload["edit_starts_at"]:
                raise ValueError("تاریخ پایان باید بعد از تاریخ شروع باشد.")
            db.set_state(user, "admin_discount_campaign_edit_max_uses", payload)
            send(chat, "سقف استفاده کل را بفرست؛ ۰ یعنی نامحدود و «.» یعنی حفظ فعلی.")
        except Exception as exc:
            send(chat, f"{exc}\nتاریخ پایان را دوباره بفرست.")
        return True

    if state == "admin_discount_campaign_edit_max_uses":
        raw = normalize_digits(text).strip()
        if raw == ".": payload["edit_max_uses"] = payload.get("original_max_uses", 0)
        elif raw.isdigit(): payload["edit_max_uses"] = int(raw)
        else:
            send(chat, "عدد صحیح نامنفی بفرست؛ ۰ یعنی نامحدود و «.» یعنی حفظ فعلی.")
            return True
        db.set_state(user, "admin_discount_campaign_edit_max_per_customer", payload)
        send(chat, "سقف استفاده هر مشتری را بفرست؛ ۰ یعنی نامحدود و «.» یعنی حفظ فعلی.")
        return True

    if state == "admin_discount_campaign_edit_max_per_customer":
        raw = normalize_digits(text).strip()
        if raw == ".": payload["edit_max_uses_per_customer"] = payload.get("original_max_uses_per_customer", 0)
        elif raw.isdigit(): payload["edit_max_uses_per_customer"] = int(raw)
        else:
            send(chat, "عدد صحیح نامنفی بفرست؛ ۰ یعنی نامحدود و «.» یعنی حفظ فعلی.")
            return True
        payload["edit_title"] = payload.get("edit_title", payload.get("original_title", ""))
        db.set_state(user, "admin_discount_campaign_edit_confirm", payload)
        send(chat, "پیش‌نمایش ویرایش کمپین\n\n"
             f"نام: {payload['edit_title']}\nشروع: {payload.get('edit_starts_at') or 'بدون محدودیت'}\n"
             f"پایان: {payload.get('edit_ends_at') or 'بدون محدودیت'}\n"
             f"سقف کل: {payload['edit_max_uses'] or 'نامحدود'}\n"
             f"سقف هر مشتری: {payload['edit_max_uses_per_customer'] or 'نامحدود'}\n\nذخیره شود؟",
             inline([[{"text":"✅ ذخیره تغییرات","callback_data":"discount_campaign_edit_confirm","style":"success"}],
                     [{"text":"❌ لغو","callback_data":"discount_campaign_edit_cancel","style":"danger"}]]))
        return True

    if state == "admin_discount_campaign_edit_confirm":
        send(chat, "برای ذخیره یا لغو ویرایش از دکمه‌های بالا استفاده کن.")
        return True

    if state == "admin_discount_quick_title":
        title = text.strip()
        if len(title) < 3 or len(title) > 120:
            send(chat, "نام تخفیف باید بین ۳ تا ۱۲۰ نویسه باشد. دوباره بفرست یا /cancel را بزن.")
            return True
        payload["title"] = title
        db.set_state(user, "admin_discount_quick_type", payload)
        send(chat, "نوع تخفیف را انتخاب کن:", discount_quick_type_keyboard())
        return True

    if state == "admin_discount_quick_amount":
        raw = normalize_digits(text).replace(",", ".").strip()
        try:
            if payload.get("discount_type") == "percent":
                amount = float(raw)
                if amount <= 0 or amount > 100:
                    raise ValueError("درصد تخفیف باید بیشتر از صفر و حداکثر ۱۰۰ باشد.")
                payload["discount_value"] = int(round(amount * 100))
            else:
                amount = parse_positive_int(raw)
                if amount is None:
                    raise ValueError("مبلغ تخفیف باید عددی مثبت و به تومان باشد.")
                payload["discount_value"] = amount
            db.set_state(user, "admin_discount_quick_scope", payload)
            send(chat, "تخفیف شامل کدام بخش شود؟", discount_quick_scope_keyboard())
        except Exception as exc:
            send(chat, f"{exc}\nمقدار تخفیف را دوباره وارد کن.")
        return True

    if state == "admin_discount_quick_preview":
        send(chat, "برای ثبت یا لغو تخفیف از دکمه‌های پیش‌نمایش استفاده کن.")
        return True

    if state == "admin_discount_campaign_title":
        title = text.strip()
        if len(title) < 3:
            send(chat, "نام کمپین باید حداقل سه نویسه باشد. دوباره نام را بفرست یا /cancel را بزن.")
            return True
        payload = {"title": title}
        db.set_state(user, "admin_discount_campaign_start", payload)
        send(chat, "تاریخ شروع کمپین چه روزی باشد؟\nقالب: ۱۴۰۵/۰۹/۲۸\nبرای بدون تاریخ شروع، - بفرست.\nبرای لغو: /cancel")
        return True

    if state == "admin_discount_campaign_start":
        try:
            payload["starts_at"] = parse_jalali_campaign_date(text)
            db.set_state(user, "admin_discount_campaign_end", payload)
            send(chat, "تاریخ پایان کمپین چه روزی باشد؟\nقالب: ۱۴۰۵/۱۰/۰۵\nروز پایان هم جزو روزهای کمپین حساب می‌شود. برای بدون تاریخ پایان، - بفرست.")
        except Exception as exc:
            send(chat, f"{exc}\nتاریخ شروع را دوباره بفرست.")
        return True

    if state == "admin_discount_campaign_end":
        try:
            payload["ends_at"] = parse_jalali_campaign_date(text, end_exclusive=True)
            if payload.get("starts_at") and payload["ends_at"] and payload["ends_at"] <= payload["starts_at"]:
                raise ValueError("تاریخ پایان باید بعد از تاریخ شروع باشد.")
            db.set_state(user, "admin_discount_campaign_max_uses", payload)
            send(chat, "سقف استفاده کل کمپین چقدر باشد؟\nفقط عدد بفرست؛ ۰ یعنی نامحدود.")
        except Exception as exc:
            send(chat, f"{exc}\nتاریخ پایان را دوباره بفرست.")
        return True

    if state == "admin_discount_campaign_max_uses":
        raw = normalize_digits(text).strip()
        if not raw.isdigit():
            send(chat, "فقط عدد صحیح نامنفی بفرست؛ ۰ یعنی نامحدود.")
            return True
        payload["max_uses"] = int(raw)
        db.set_state(user, "admin_discount_campaign_max_per_customer", payload)
        send(chat, "سقف استفاده برای هر مشتری چقدر باشد؟\nفقط عدد بفرست؛ ۰ یعنی نامحدود.")
        return True

    if state == "admin_discount_campaign_max_per_customer":
        raw = normalize_digits(text).strip()
        if not raw.isdigit():
            send(chat, "فقط عدد صحیح نامنفی بفرست؛ ۰ یعنی نامحدود.")
            return True
        payload["max_uses_per_customer"] = int(raw)
        db.set_state(user, "admin_discount_campaign_confirm", payload)
        send(chat,
             "پیش‌نمایش کمپین\n\n"
             f"نام: {payload['title']}\nشروع (UTC): {payload.get('starts_at') or 'بدون محدودیت'}\n"
             f"پایان انحصاری (UTC): {payload.get('ends_at') or 'بدون محدودیت'}\n"
             f"سقف کل: {payload['max_uses'] or 'نامحدود'}\n"
             f"سقف هر مشتری: {payload['max_uses_per_customer'] or 'نامحدود'}\n\n"
             "اطلاعات تأیید می‌شود؟",
             inline([[{"text":"✅ تأیید و ادامه","callback_data":"discount_campaign_confirm","style":"success"}],
                     [{"text":"❌ لغو ساخت کمپین","callback_data":"discount_campaign_cancel","style":"danger"}]]))
        return True

    if state == "admin_discount_campaign_confirm":
        send(chat, "برای ثبت کمپین از دکمه «تأیید و ادامه» استفاده کن یا /cancel را بفرست.")
        return True

    if state == "admin_discount_rule_amount":
        raw = normalize_digits(text).replace(",", ".").strip()
        try:
            if payload.get("discount_type") == "percent":
                amount = float(raw)
                if amount <= 0 or amount > 100:
                    raise ValueError("درصد تخفیف باید بیشتر از صفر و حداکثر ۱۰۰ باشد.")
                payload["discount_value"] = int(round(amount * 100))
            else:
                amount = parse_positive_int(raw)
                if amount is None:
                    raise ValueError("مبلغ تخفیف باید عددی مثبت و به تومان باشد.")
                payload["discount_value"] = amount
            db.set_state(user, "admin_discount_rule_scope", payload)
            send(chat, "محدوده اعمال تخفیف را انتخاب کن:", discount_rule_scope_keyboard())
        except Exception as exc:
            send(chat, f"{exc}\nمقدار تخفیف را دوباره وارد کن.")
        return True

    if state == "admin_discount_rule_min_order":
        raw = normalize_digits(text).replace(",", "").strip()
        if not raw.isdigit():
            send(chat, "حداقل مبلغ باید عدد صحیح نامنفی باشد؛ ۰ یعنی بدون محدودیت.")
            return True
        payload["min_order_amount"] = int(raw)
        db.set_state(user, "admin_discount_rule_min_quantity", payload)
        send(chat, "حداقل تعداد کالا در سفارش چقدر باشد؟\nعدد صحیح وارد کن؛ ۰ یعنی بدون محدودیت.")
        return True

    if state == "admin_discount_rule_min_quantity":
        raw = normalize_digits(text).strip()
        if not raw.isdigit():
            send(chat, "حداقل تعداد باید عدد صحیح نامنفی باشد؛ ۰ یعنی بدون محدودیت.")
            return True
        payload["min_quantity"] = int(raw)
        db.set_state(user, "admin_discount_rule_max_discount", payload)
        send(chat, "سقف مبلغ تخفیف چقدر باشد؟\nمبلغ را به تومان وارد کن؛ ۰ یعنی بدون سقف.")
        return True

    if state == "admin_discount_rule_max_discount":
        raw = normalize_digits(text).replace(",", "").strip()
        if not raw.isdigit():
            send(chat, "سقف تخفیف باید عدد صحیح نامنفی باشد؛ ۰ یعنی بدون سقف.")
            return True
        payload["max_discount"] = int(raw)
        db.set_state(user, "admin_discount_rule_requires_code", payload)
        send(chat, "آیا مشتری برای استفاده از این تخفیف باید کد وارد کند؟",
             inline([[{"text": "بله، کد لازم است", "callback_data": "discount_rule_code:yes"},
                      {"text": "خیر، خودکار اعمال شود", "callback_data": "discount_rule_code:no"}],
                     [{"text": "❌ لغو", "callback_data": "discount_rule_cancel", "style": "danger"}]]))
        return True

    if state == "admin_discount_rule_targets":
        send(chat, "موارد مشمول را با دکمه‌ها انتخاب کن و سپس «پایان انتخاب» را بزن.")
        return True

    if state == "admin_discount_rule_preview":
        send(chat, "برای ثبت یا لغو قانون از دکمه‌های پیش‌نمایش استفاده کن.")
        return True

    if state == "admin_discount_code_value":
        code = normalize_digits(text).strip().upper()
        if not re.fullmatch(r"[A-Z0-9_]{3,32}", code):
            send(chat, "کد باید ۳ تا ۳۲ نویسه انگلیسی، عدد یا زیرخط باشد. دوباره وارد کن.")
            return True
        payload["discount_code"] = code
        db.set_state(user, "admin_discount_code_max_uses", payload)
        send(chat, "سقف استفاده از این کد برای همه مشتریان چقدر باشد؟\n۰ یعنی نامحدود.")
        return True

    if state == "admin_discount_code_max_uses":
        raw = normalize_digits(text).strip()
        if not raw.isdigit():
            send(chat, "فقط عدد صحیح نامنفی وارد کن؛ ۰ یعنی نامحدود.")
            return True
        payload["code_max_uses"] = int(raw)
        db.set_state(user, "admin_discount_code_max_per_customer", payload)
        send(chat, "هر مشتری حداکثر چند بار بتواند از این کد استفاده کند؟\n۰ یعنی نامحدود.")
        return True

    if state == "admin_discount_code_max_per_customer":
        raw = normalize_digits(text).strip()
        if not raw.isdigit():
            send(chat, "فقط عدد صحیح نامنفی وارد کن؛ ۰ یعنی نامحدود.")
            return True
        payload["code_max_uses_per_customer"] = int(raw)
        db.set_state(user, "admin_discount_code_preview", payload)
        send(chat,
             f"پیش‌نمایش کد تخفیف\n\nکد: {payload['discount_code']}\n"
             f"سقف کل استفاده: {payload['code_max_uses'] or 'نامحدود'}\n"
             f"سقف هر مشتری: {payload['code_max_uses_per_customer'] or 'نامحدود'}\n\n"
             "کد با این مشخصات ثبت شود؟",
             inline([[{"text": "✅ تأیید و ثبت کد", "callback_data": "discount_code_confirm", "style": "success"}],
                     [{"text": "❌ لغو", "callback_data": "discount_rule_cancel", "style": "danger"}]]))
        return True

    if state == "admin_discount_code_preview":
        send(chat, "برای ثبت کد از دکمه «تأیید و ثبت کد» استفاده کن.")
        return True

    # ----------------------------------------------
    # تنظیمات هویت ربات
    # ----------------------------------------------

    if state == "admin_bot_name_input":
        value = text.strip()
        if not value:
            send(chat, "نام ربات نمی‌تواند خالی باشد. نام را دوباره بفرست:")
            return True
        try:
            api.set_my_name(value)
            db.admin_log(user, "bot_name_update", "نام ربات از پنل مدیریت تغییر کرد")
            clear_state(user)
            send(chat, "✅ نام ربات با موفقیت تغییر کرد.", bot_identity_menu())
        except Exception:
            log.exception("Bot name update failed")
            send(chat, "❌ تغییر نام ربات انجام نشد. دوباره تلاش کن یا به پنل برگرد.", bot_identity_menu())
        return True

    if state == "admin_bot_description_input":
        value = text.strip()
        if not value:
            send(chat, "توضیحات نمی‌تواند خالی باشد. متن را دوباره بفرست:")
            return True
        try:
            api.set_my_description(value)
            db.admin_log(user, "bot_description_update", "توضیحات ربات از پنل مدیریت تغییر کرد")
            clear_state(user)
            send(chat, "✅ توضیحات ربات با موفقیت تغییر کرد.", bot_identity_menu())
        except Exception:
            log.exception("Bot description update failed")
            send(chat, "❌ تغییر توضیحات ربات انجام نشد. دوباره تلاش کن یا به پنل برگرد.", bot_identity_menu())
        return True

    # ----------------------------------------------
    # پاسخ پشتیبانی
    # ----------------------------------------------

    if state == "admin_product_intake_collect":
        if text in ("پایان تصاویر", "اتمام تصاویر", "تمام تصاویر"):
            finish_product_intake_images(user, chat, payload)
        else:
            send(chat, "عکس‌های محصول را ارسال کن؛ برای پایان، «پایان تصاویر» را بفرست.")
        return True

    if state == "admin_product_intake_price":
        price = parse_positive_int(text)
        if price is None:
            send(chat, "قیمت معتبر نیست. مبلغ را فقط به تومان و به‌صورت عدد مثبت وارد کن.")
            return True
        payload["price"] = price
        components = payload.get("bundle_components") or []
        if components:
            payload["component_stock_index"] = 0
            set_admin_state(user, "admin_product_intake_component_stock", payload)
            send(chat, f"قیمت کل ست ثبت شد. موجودی اولیه «{components[0]['title']}» را وارد کن:")
        else:
            set_admin_state(user, "admin_product_intake_stock", payload)
            send(chat, "موجودی اولیه محصول را وارد کن:")
        return True

    if state == "admin_product_intake_stock":
        normalized = normalize_digits(text).strip()
        if not normalized.isascii() or not normalized.isdigit():
            send(chat, "موجودی باید عدد صحیح و غیرمنفی باشد.")
            return True
        payload["stock"] = int(normalized)
        show_product_intake_preview(user, chat, payload)
        return True

    if state == "admin_product_intake_component_stock":
        normalized = normalize_digits(text).strip()
        if not normalized.isascii() or not normalized.isdigit():
            send(chat, "موجودی باید عدد صحیح و غیرمنفی باشد.")
            return True
        components = payload.get("bundle_components") or []
        index = safe_int(payload.get("component_stock_index"), -1)
        if index < 0 or index >= len(components):
            clear_state(user)
            send(chat, "مرحله ثبت اجزای ست نامعتبر شد. ثبت محصول را دوباره آغاز کن.")
            return True
        components[index]["stock"] = int(normalized)
        index += 1
        payload["component_stock_index"] = index
        if index < len(components):
            set_admin_state(user, "admin_product_intake_component_stock", payload)
            send(chat, f"موجودی اولیه «{components[index]['title']}» را وارد کن:")
        else:
            show_product_intake_preview(user, chat, payload)
        return True



    if state == "admin_product_intake_preview":
        send(chat, "برای ثبت یا لغو، از دکمه‌های پیش‌نمایش استفاده کن.")
        return True

    if state == "admin_support_reply":
        customer_id = safe_int(
            payload.get("customer_id")
        )

        if not customer_id:
            clear_state(user)
            send(chat, "شناسه مشتری نامعتبر است.")
            return True

        if not text:
            send(chat, "متن پاسخ خالی است.")
            return True

        try:
            api.send(
                customer_id,
                "💬 پاسخ پشتیبانی مدیر فروشگاه:\n\n" + text,
                main_menu()
            )

            clear_state(user)

            db.admin_log(
                user,
                "support_reply",
                f"customer_id={customer_id}"
            )

            send(
                chat,
                "✅ پاسخ ارسال شد.",
                admin_home()
            )

        except Exception:
            log.exception("Support reply failed")
            send(chat, "ارسال پاسخ ناموفق بود.")

        return True

    # ----------------------------------------------
    # انتشار عمومی
    # ----------------------------------------------

    if state == "admin_broadcast_caption":
        payload["caption"] = (
            ""
            if text == "-"
            else text
        )

        show_broadcast_preview(
            user,
            chat,
            payload
        )

        return True

    if state == "admin_broadcast_confirm":
        send(
            chat,
            "از دکمه‌های پیش‌نمایش استفاده کنید."
        )
        return True

    # ----------------------------------------------
    # افزودن محصول
    # ----------------------------------------------

    if state == "admin_add_title":
        if len(text) < 2:
            send(chat, "نام محصول معتبر نیست.")
            return True

        payload["title"] = text

        db.set_state(
            user,
            "admin_add_category",
            payload
        )

        send(
            chat,
            "دسته‌بندی محصول را انتخاب کنید:",
            category_keyboard()
        )

        return True

    if state == "admin_add_description":
        payload["description"] = (
            ""
            if text == "-"
            else text
        )

        category = payload.get(
            "category",
            "other"
        )

        fields = PRODUCT_ATTRIBUTE_FIELDS.get(
            category,
            []
        )

        if fields:
            payload["attribute_index"] = 0

            db.set_state(
                user,
                "admin_add_product_attr",
                payload
            )

            key, title = fields[0]

            send(
                chat,
                f"📋 ویژگی «{title}» را وارد کنید.\n\n"
                "برای ثبت‌نکردن این ویژگی، - بفرستید."
            )

        else:
            db.set_state(
                user,
                "admin_add_variant",
                payload
            )

            send(
                chat,
                "نام تنوع محصول را وارد کنید.\n\n"
                "مثال: مشکی XL"
            )

        return True

    # ----------------------------------------------
    # ویژگی‌های محصول
    # ----------------------------------------------

    if state == "admin_add_product_attr":
        category = payload.get(
            "category",
            "other"
        )

        fields = PRODUCT_ATTRIBUTE_FIELDS.get(
            category,
            []
        )

        index = safe_int(
            payload.get("attribute_index")
        )

        if index >= len(fields):
            db.set_state(
                user,
                "admin_add_variant",
                payload
            )

            send(
                chat,
                "نام اولین تنوع محصول را وارد کنید:"
            )

            return True

        key, title = fields[index]

        if text != "-":
            payload.setdefault(
                "attributes",
                {}
            )

            payload["attributes"][title] = text

        index += 1

        if index < len(fields):
            payload["attribute_index"] = index

            db.set_state(
                user,
                "admin_add_product_attr",
                payload
            )

            next_key, next_title = fields[index]

            send(
                chat,
                f"📋 ویژگی «{next_title}» را وارد کنید.\n\n"
                "برای ثبت‌نکردن، - بفرستید."
            )

        else:
            db.set_state(
                user,
                "admin_add_variant",
                payload
            )

            send(
                chat,
                "نام اولین تنوع محصول را وارد کنید.\n\n"
                "مثال: مشکی XL"
            )

        return True

    if state == "admin_add_variant":
        if not text:
            send(chat, "نام تنوع را وارد کنید.")
            return True

        payload["variant"] = text
        payload["variant_attributes"] = {}

        category = payload.get(
            "category",
            "other"
        )

        fields = VARIANT_ATTRIBUTE_FIELDS.get(
            category,
            []
        )

        if fields:
            payload["variant_attr_index"] = 0

            db.set_state(
                user,
                "admin_add_variant_attr",
                payload
            )

            _, title = fields[0]

            send(
                chat,
                f"ویژگی «{title}» این تنوع را وارد کنید.\n\n"
                "برای ثبت‌نکردن، - بفرستید."
            )

        else:
            db.set_state(
                user,
                "admin_add_price",
                payload
            )

            send(
                chat,
                "قیمت تنوع را به تومان وارد کنید:"
            )

        return True

    if state == "admin_add_variant_attr":
        category = payload.get(
            "category",
            "other"
        )

        fields = VARIANT_ATTRIBUTE_FIELDS.get(
            category,
            []
        )

        index = safe_int(
            payload.get("variant_attr_index")
        )

        if index >= len(fields):
            db.set_state(
                user,
                "admin_add_price",
                payload
            )

            send(
                chat,
                "قیمت تنوع را به تومان وارد کنید:"
            )

            return True

        key, title = fields[index]

        if text != "-":
            payload.setdefault(
                "variant_attributes",
                {}
            )

            payload["variant_attributes"][title] = text

        index += 1

        if index < len(fields):
            payload["variant_attr_index"] = index

            db.set_state(
                user,
                "admin_add_variant_attr",
                payload
            )

            _, next_title = fields[index]

            send(
                chat,
                f"ویژگی «{next_title}» را وارد کنید.\n\n"
                "برای رد کردن، - بفرستید."
            )

        else:
            db.set_state(
                user,
                "admin_add_price",
                payload
            )

            send(
                chat,
                "قیمت تنوع را به تومان وارد کنید:"
            )

        return True

    if state == "admin_add_price":
        price = parse_positive_int(text)

        if price is None:
            send(chat, "قیمت باید عدد مثبت باشد.")
            return True

        payload["price"] = price

        db.set_state(
            user,
            "admin_add_stock",
            payload
        )

        send(
            chat,
            "موجودی اولیه را وارد کنید:"
        )

        return True

    if state == "admin_add_stock":
        normalized = normalize_digits(text).strip()

        if (
            not normalized.isascii()
            or not normalized.isdigit()
        ):
            send(
                chat,
                "موجودی باید عدد صحیح و غیرمنفی باشد."
            )
            return True

        payload["stock"] = int(normalized)

        db.set_state(
            user,
            "admin_add_photo",
            payload
        )

        send(
            chat,
            "حالا عکس محصول را ارسال کنید."
        )

        return True

    # ----------------------------------------------
    # ویرایش محصول
    # ----------------------------------------------

    if state == "admin_edit_product_title":
        if len(text) < 2:
            send(chat, "نام محصول معتبر نیست.")
            return True

        payload["title"] = text

        db.set_state(
            user,
            "admin_edit_product_desc",
            payload
        )

        send(
            chat,
            "توضیحات جدید را وارد کنید.\n"
            "برای خالی‌کردن، - بفرستید."
        )

        return True

    if state == "admin_edit_product_desc":
        description = (
            ""
            if text == "-"
            else text
        )

        ok = db.update_product(
            payload["product_id"],
            title=payload["title"],
            description=description
        )

        clear_state(user)

        send(
            chat,
            "✅ مشخصات محصول ویرایش شد."
            if ok
            else "❌ ویرایش انجام نشد.",
            admin_home()
        )

        return True

    if state == "admin_edit_product_attrs":
        attrs = parse_attributes_text(text)

        if not attrs and text != "-":
            send(
                chat,
                "فرمت ویژگی‌ها درست نیست.\n\n"
                "مثال:\n"
                "برند: نایک\n"
                "مدل: Air Max\n"
                "جنس: پنبه"
            )
            return True

        if text == "-":
            attrs = {}

        ok = db.update_product(
            payload["product_id"],
            attributes=attrs
        )

        clear_state(user)

        send(
            chat,
            "✅ ویژگی‌های محصول ذخیره شد."
            if ok
            else "❌ ذخیره ویژگی‌ها ناموفق بود.",
            admin_home()
        )

        return True

    # ----------------------------------------------
    # ویژگی‌های تنوع
    # ----------------------------------------------

    if state == "admin_variant_attrs":
        attrs = parse_attributes_text(text)

        if not attrs and text != "-":
            send(
                chat,
                "فرمت ویژگی‌ها درست نیست.\n\n"
                "مثال:\n"
                "سایز: XL\n"
                "رنگ: مشکی"
            )
            return True

        if text == "-":
            attrs = {}

        ok = db.update_variant(
            payload["variant_id"],
            attributes=attrs
        )

        clear_state(user)

        send(
            chat,
            "✅ ویژگی‌های تنوع ذخیره شد."
            if ok
            else "❌ ذخیره ویژگی‌ها ناموفق بود.",
            admin_home()
        )

        return True

    # ----------------------------------------------
    # افزودن تنوع جدید
    # ----------------------------------------------

    if state == "admin_new_variant_title":
        if not text:
            send(chat, "نام تنوع را وارد کنید.")
            return True

        payload["title"] = text
        db.set_state(
            user,
            "admin_new_variant_price",
            payload
        )

        send(
            chat,
            "قیمت تنوع را وارد کنید:"
        )

        return True

    if state == "admin_new_variant_price":
        price = parse_positive_int(text)

        if price is None:
            send(chat, "قیمت نامعتبر است.")
            return True

        payload["price"] = price

        db.set_state(
            user,
            "admin_new_variant_stock",
            payload
        )

        send(chat, "موجودی تنوع را وارد کنید:")
        return True

    if state == "admin_new_variant_stock":
        normalized = normalize_digits(text).strip()

        if not normalized.isascii() or not normalized.isdigit():
            send(chat, "موجودی باید عدد صحیح باشد.")
            return True

        payload["stock"] = int(normalized)

        db.set_state(
            user,
            "admin_new_variant_attrs",
            payload
        )

        send(
            chat,
            "ویژگی‌های تنوع را وارد کنید.\n\n"
            "مثال:\n"
            "سایز: XL\n"
            "رنگ: مشکی\n\n"
            "برای بدون ویژگی، - بفرستید."
        )

        return True

    if state == "admin_new_variant_attrs":
        attrs = parse_attributes_text(text)

        if text == "-":
            attrs = {}

        try:
            db.add_variant(
                payload["product_id"],
                payload["title"],
                payload["price"],
                payload["stock"],
                attrs
            )

        except Exception:
            log.exception("Add variant failed")
            send(chat, "افزودن تنوع ناموفق بود.")
            return True

        clear_state(user)

        send(
            chat,
            "✅ تنوع جدید اضافه شد.",
            admin_home()
        )

        return True

    # ----------------------------------------------
    # ویرایش تنوع
    # ----------------------------------------------

    if state in (
        "admin_variant_title",
        "admin_variant_price",
        "admin_variant_stock",
        "admin_variant_cost_price"
    ):
        variant_id = payload.get("variant_id")
        field = payload.get("field")

        if field == "title":
            if not text:
                send(chat, "نام تنوع خالی است.")
                return True

            value = text

        else:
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

        try:
            if field == "cost_price":
                ok = db.set_variant_cost_price(
                    variant_id, None if value == 0 else value, user
                )
            else:
                ok = db.update_variant(
                    variant_id,
                    **{field: value}
                )

        except Exception:
            log.exception("Variant update failed")
            send(chat, "ذخیره تغییر ناموفق بود.")
            return True

        clear_state(user)

        send(
            chat,
            "✅ تغییر ذخیره شد."
            if ok
            else "❌ تغییر ذخیره نشد.",
            admin_home()
        )

        return True

    # ----------------------------------------------
    # پرداخت
    # ----------------------------------------------

    if state == "admin_payment":
        if not text:
            send(chat, "اطلاعات پرداخت نمی‌تواند خالی باشد.")
            return True

        db.set_setting(
            "payment_info",
            text
        )

        clear_state(user)

        db.admin_log(
            user,
            "payment_settings",
            "تغییر اطلاعات پرداخت"
        )

        send(
            chat,
            "✅ اطلاعات پرداخت ذخیره شد.",
            admin_home()
        )

        return True

    # ----------------------------------------------
    # ارسال
    # ----------------------------------------------

    if state in (
        "admin_shipping_post",
        "admin_shipping_tipax"
    ):
        normalized = normalize_digits(text).strip()

        if (
            not normalized.isascii()
            or not normalized.isdigit()
        ):
            send(chat, "هزینه ارسال باید عدد باشد.")
            return True

        method = (
            "post"
            if state == "admin_shipping_post"
            else "tipax"
        )

        cost = int(normalized)

        db.set_setting(
            f"shipping_cost_{method}",
            str(cost)
        )

        clear_state(user)

        send(
            chat,
            "✅ هزینه ارسال ذخیره شد.",
            admin_home()
        )

        return True

    return False


# ==================================================
# پیام‌های متنی
# ==================================================



def show_campaign_hub(chat):
    events = campaign_hub.list_calendar_events()
    raffles = campaign_hub.list_raffles(limit=8)
    scheduled = campaign_hub.list_scheduled_posts(limit=100)
    ready = sum(1 for x in scheduled if x.get("status") == "scheduled")
    lines = ["🎯 مرکز مدیریت جشنواره‌ها", "",
             f"کمپین‌های ثبت‌شده: {len(events)}",
             f"پست‌های زمان‌بندی‌شده: {ready}",
             f"قرعه‌کشی‌ها: {len(raffles)}", "",
             "📅 رویدادهای کمپین:"]
    for event in events[:8]:
        lines.append(f"#{event['id']} | {event['title']} | {event['status']} | {event.get('starts_at') or 'بدون تاریخ شروع'}")
    if not events:
        lines.append("هنوز کمپینی ثبت نشده است.")
    rows = [
        [{"text": "📅 تقویم کمپین‌ها", "callback_data": "campaign_hub_calendar"}],
        [{"text": "🎁 مدیریت قرعه‌کشی‌ها", "callback_data": "campaign_hub_raffles"}],
        [{"text": "➕ ساخت قرعه‌کشی", "callback_data": "campaign_hub_raffle_new"}],
        [{"text": "🗓 پست‌های زمان‌بندی‌شده", "callback_data": "campaign_hub_scheduled"}],
        [{"text": "📈 گزارش عملکرد کمپین", "callback_data": "campaign_hub_report"}],
        [{"text": "🔙 بازگشت به تخفیف‌ها", "callback_data": "discount_admin"}]
    ]
    send(chat, "\n".join(lines), inline(rows))


def show_campaign_hub_calendar(chat):
    events = campaign_hub.list_calendar_events()
    lines = ["📅 تقویم کمپین‌ها", ""]
    for event in events[:30]:
        lines.append(
            f"#{event['id']} | {event['title']}\n"
            f"وضعیت: {event['status']}\n"
            f"شروع: {event.get('starts_at') or 'ثبت نشده'}\n"
            f"پایان: {event.get('ends_at') or 'ثبت نشده'}"
        )
    if not events:
        lines.append("کمپینی برای نمایش وجود ندارد.")
    send(chat, "\n\n".join(lines),
         inline([[{"text": "🔙 مرکز جشنواره‌ها", "callback_data": "campaign_hub_home"}]]))


def show_campaign_hub_raffles(chat):
    raffles = campaign_hub.list_raffles(limit=30)
    lines = ["🎁 قرعه‌کشی‌ها", ""]
    rows = []
    for raffle in raffles:
        lines.append(
            f"#{raffle['id']} | {raffle['title']}\n"
            f"جایزه: {raffle['prize']}\n"
            f"خریداران واجد شرایط: {raffle['entries_count']} نفر (هر مشتری یک شانس)\n"
            f"وضعیت: {raffle['status']}"
        )
        if raffle["status"] in ("open", "closed"):
            rows.append([{"text": f"🎲 اجرای قرعه‌کشی #{raffle['id']}", "callback_data": f"campaign_hub_draw:{raffle['id']}"}])
        if raffle["status"] == "open":
            rows.append([{"text": f"⛔ بستن مهلت #{raffle['id']}", "callback_data": f"campaign_hub_close:{raffle['id']}"}])
    if not raffles:
        lines.append("هنوز قرعه‌کشی‌ای ساخته نشده است.")
    rows.append([{"text": "➕ ساخت قرعه‌کشی", "callback_data": "campaign_hub_raffle_new"}])
    rows.append([{"text": "🔙 مرکز جشنواره‌ها", "callback_data": "campaign_hub_home"}])
    send(chat, "\n\n".join(lines), inline(rows))


def show_campaign_hub_scheduled(chat):
    posts = campaign_hub.list_scheduled_posts(limit=30)
    labels = {"scheduled": "زمان‌بندی‌شده", "sending": "در حال ارسال",
              "published": "منتشرشده", "failed": "ناموفق", "cancelled": "لغوشده"}
    lines = ["🗓 پست‌های زمان‌بندی‌شده", ""]
    rows = []
    for post in posts:
        lines.append(f"#{post['id']} | {labels.get(post['status'], post['status'])}\n{post['scheduled_at']}\n{post.get('text') or 'پست تصویری'}")
        if post["status"] == "scheduled":
            rows.append([{"text": f"لغو پست #{post['id']}", "callback_data": f"campaign_hub_post_cancel:{post['id']}"}])
    if not posts:
        lines.append("هنوز پستی زمان‌بندی نشده است.")
    rows.append([{"text": "➕ زمان‌بندی پیام متنی", "callback_data": "campaign_hub_post_new"}])
    rows.append([{"text": "🔙 مرکز جشنواره‌ها", "callback_data": "campaign_hub_home"}])
    send(chat, "\n\n".join(lines), inline(rows))



def process_message(message):
    user = get_user(message)
    chat = get_chat(message)
    text = (message.get("text") or "").strip()

    if not user or not chat:
        return


    if text == "🎁 قرعه‌کشی‌ها":
        raffles = campaign_hub.list_raffles(open_only=True, limit=20)
        rows = []
        lines = ["🎁 قرعه‌کشی‌های فعال", ""]
        for raffle in raffles:
            lines.append(
                f"#{raffle['id']} | {raffle['title']}\n"
                f"جایزه: {raffle['prize']}\n"
                f"{raffle.get('conditions') or 'شرایط خاصی ثبت نشده است.'}\n"
                "با ثبت و تأیید پرداخت خرید از ربات، به‌صورت خودکار وارد قرعه‌کشی می‌شوید."
            )
        if not raffles:
            lines.append("در حال حاضر قرعه‌کشی فعالی وجود ندارد.")
        send(chat, "\n\n".join(lines), inline(rows))
        return


    state, state_data = state_payload(user)

    if state == "admin_campaign_post_text" and not text.startswith("/"):
        if not admin_required(user):
            clear_state(user)
            send(chat, "نشست مدیریت معتبر نیست.")
            return
        if not text or len(text) > 3500:
            send(chat, "متن پیام باید بین ۱ تا ۳۵۰۰ نویسه باشد.")
            return
        state_data["text"] = text
        set_admin_state(user, "admin_campaign_post_time", state_data)
        send(chat, "زمان انتشار را با تاریخ، ساعت و منطقه زمانی وارد کن؛ مثال 2026-12-20T09:00:00+03:30:")
        return
    if state == "admin_campaign_post_time" and not text.startswith("/"):
        if not admin_required(user):
            clear_state(user)
            send(chat, "نشست مدیریت معتبر نیست.")
            return
        try:
            post_id = campaign_hub.create_scheduled_post(None, state_data.get("text", ""), "", normalize_digits(text))
            clear_state(user)
            db.admin_log(user, "campaign_scheduled_post_create", f"post_id={post_id}")
            send(chat, f"پیام متنی برای انتشار زمان‌بندی شد. شناسه: #{post_id}",
                 inline([[{"text": "🗓 مشاهده زمان‌بندی‌ها", "callback_data": "campaign_hub_scheduled"}]]))
        except Exception as exc:
            send(chat, f"زمان‌بندی انجام نشد: {str(exc)[:180]}")
        return
    if state == "admin_campaign_raffle_title" and not text.startswith("/"):
        if not admin_required(user):
            clear_state(user)
            send(chat, "نشست مدیریت معتبر نیست.")
            return
        if not 3 <= len(text) <= 100:
            send(chat, "عنوان باید بین ۳ تا ۱۰۰ نویسه باشد.")
            return
        state_data["title"] = text
        set_admin_state(user, "admin_campaign_raffle_prize", state_data)
        send(chat, "شرح جایزه را وارد کن:")
        return
    if state == "admin_campaign_raffle_prize" and not text.startswith("/"):
        if not admin_required(user):
            clear_state(user)
            send(chat, "نشست مدیریت معتبر نیست.")
            return
        if not 2 <= len(text) <= 300:
            send(chat, "شرح جایزه باید بین ۲ تا ۳۰۰ نویسه باشد.")
            return
        state_data["prize"] = text
        set_admin_state(user, "admin_campaign_raffle_conditions", state_data)
        send(chat, "شرایط شرکت را وارد کن؛ اگر شرطی ندارد، فقط «-» بفرست:")
        return
    if state == "admin_campaign_raffle_conditions" and not text.startswith("/"):
        if not admin_required(user):
            clear_state(user)
            send(chat, "نشست مدیریت معتبر نیست.")
            return
        state_data["conditions"] = "" if text == "-" else text
        set_admin_state(user, "admin_campaign_raffle_close", state_data)
        send(chat, "زمان پایان قرعه‌کشی را وارد کن. برای جشنواره یلدایی، فقط «پیش‌فرض» بفرست تا مهلت تا پایان ۲ دی ۱۴۰۵ تنظیم شود.\nبرای تاریخ دلخواه از قالب ISO همراه منطقه زمانی استفاده کن؛ مثال 2026-12-23T23:59:59+03:30. برای بدون مهلت «-» بفرست:")
        return
    if state == "admin_campaign_raffle_close" and not text.startswith("/"):
        if not admin_required(user):
            clear_state(user)
            send(chat, "نشست مدیریت معتبر نیست.")
            return
        try:
            if text.strip() in ("پیش‌فرض", "پيش‌فرض", "default"):
                closes_at = "2026-12-23T23:59:59+03:30"
            else:
                closes_at = "" if text == "-" else normalize_digits(text)
            raffle_id = campaign_hub.create_raffle(
                state_data["title"], state_data["prize"],
                state_data.get("conditions", ""), closes_at
            )
            clear_state(user)
            db.admin_log(user, "campaign_raffle_create", f"raffle_id={raffle_id}")
            send(chat, f"قرعه‌کشی #{raffle_id} ساخته شد. از شروع امروز تا پایان مهلت، مشتریانی که سفارششان از طریق ربات ثبت و پرداختشان تأیید شود، به‌صورت خودکار وارد قرعه‌کشی می‌شوند. هر مشتری یک شانس دارد.",
                 inline([[{"text": "🎁 مدیریت قرعه‌کشی‌ها", "callback_data": "campaign_hub_raffles"}]]))
        except Exception as exc:
            send(chat, f"ثبت قرعه‌کشی انجام نشد: {str(exc)[:180]}")
        return

    # ----------------------------------------------
    # شروع
    # ----------------------------------------------

    if text.startswith("/start"):
        register_started_user(user)

        parts = text.split(maxsplit=1)
        payload = parts[1] if len(parts) > 1 else ""

        state, _ = state_payload(user)

        if state != "receipt":
            clear_state(user)

        if payload.startswith("product_"):
            try:
                product_id = int(
                    payload.split("_", 1)[1]
                )

                show_product(
                    chat,
                    product_id
                )

            except (ValueError, IndexError):
                send(
                    chat,
                    "لینک محصول معتبر نیست.",
                    main_menu()
                )

            return

        send(
            chat,
            f"به {config.STORE_TITLE} خوش آمدید.",
            main_menu()
        )

        return

    # ----------------------------------------------
    # لغو
    # ----------------------------------------------

    if text == "/cancel":
        state, cancel_payload = state_payload(user)

        if state and state.startswith("admin_discount_") and cancel_payload.get("campaign_id") and not cancel_payload.get("editing"):
            db.set_discount_campaign_status(cancel_payload["campaign_id"], "archived")

        if state == "receipt":
            send(
                chat,
                "برای تکمیل سفارش باید رسید را ارسال کنید."
            )
            return

        clear_state(user)

        send(
            chat,
            "عملیات لغو شد.",
            main_menu()
        )

        return

    # ----------------------------------------------
    # State
    # ----------------------------------------------

    state, state_data = state_payload(user)
    if state == "admin_campaign_studio_queue_caption":
        if not admin_required(user):
            clear_state(user)
            send(chat, "نشست مدیریت معتبر نیست.")
            return
        if text.lower() == "/cancel":
            clear_state(user)
            send(chat, "ویرایش کپشن لغو شد.", inline([[{"text": "🗂 بازگشت به صف انتشار", "callback_data": "campaign_studio_queue"}]]))
            return
        caption_value = "" if text == "حذف کپشن" else text
        if not caption_value and text != "حذف کپشن":
            send(chat, "کپشن خالی است. متن کپشن را بفرست یا برای استفاده از کپشن پیش‌فرض بنویس: حذف کپشن")
            return
        if len(caption_value) > 1000:
            send(chat, "کپشن بیش از ۱۰۰۰ نویسه است؛ کوتاه‌ترش کن.")
            return
        queue_id = safe_int(state_data.get("queue_id"))
        if not queue_id or not db.set_campaign_studio_caption(queue_id, caption_value):
            clear_state(user)
            send(chat, "ذخیره کپشن انجام نشد؛ ممکن است تصویر قبلاً منتشر شده باشد.", inline([[{"text": "🗂 بازگشت به صف انتشار", "callback_data": "campaign_studio_queue"}]]))
            return
        clear_state(user)
        send(chat, "✅ کپشن اختصاصی این تصویر ذخیره شد.", inline([[{"text": "🗂 بازگشت به صف انتشار", "callback_data": "campaign_studio_queue"}]]))
        return

    if process_customer_state(
        user,
        chat,
        message
    ):
        return

    # ----------------------------------------------
    # ورود مدیریت
    # ----------------------------------------------

    if text in (
        "/admin",
        "🔐 ورود مدیریت"
    ):
        if admin_required(user):
            send(
                chat,
                "پنل مدیریت:",
                admin_home()
            )
        else:
            begin_admin_login(
                user,
                chat
            )

        return

    # ----------------------------------------------
    # مدیریت
    # ----------------------------------------------

    if admin_required(user):

        if text == "📦 کالاها":
            show_admin_products_menu(chat)
            return
        if text == "🧾 فروش و سفارش‌ها":
            show_admin_sales_menu(chat)
            return
        if text == "🎯 بازاریابی و جشنواره":
            show_admin_marketing_menu(chat)
            return
        if text == "⚙️ تنظیمات فروشگاه":
            show_admin_settings_menu(chat)
            return
        if text == "📣 مدیریت کانال":
            show_admin_channel_menu(chat)
            return
        if text == "📘 راهنما":
            show_admin_comprehensive_guide(chat, 0)
            return

        if text == "📘 راهنمای جامع مدیریت":
            show_admin_comprehensive_guide(chat, 0)
            return

        if text == "🤖 تنظیمات هویت ربات":
            send(chat, "🤖 تنظیمات هویت ربات گام استایل:", bot_identity_menu())
            return

        # ابزارهای هویت بازو، فقط برای مدیر اصلی با نشست معتبر
        if text == "/botinfo":
            try:
                me = api.get_me() or {}
                name = api.get_my_name() or {}
                description = api.get_my_description() or {}
                send(
                    chat,
                    "🤖 اطلاعات بازوی فروشگاه\n\n"
                    f"شناسه: {me.get('id', '-')}\n"
                    f"نام کاربری: @{me.get('username', '-')}\n"
                    f"نام: {name.get('name', '-') if isinstance(name, dict) else name}\n"
                    f"توضیحات: {description.get('description', '-') if isinstance(description, dict) else description}",
                    admin_home()
                )
            except Exception:
                log.exception("Bot profile lookup failed")
                send(chat, "دریافت اطلاعات بازو ناموفق بود.")
            return

        if text.startswith("/botname "):
            value = text.split(" ", 1)[1].strip()
            if not value:
                send(chat, "نام جدید را بعد از /botname وارد کن.")
                return
            try:
                api.set_my_name(value)
                db.admin_log(user, "bot_name_update", "نام بازو تغییر کرد")
                send(chat, "✅ درخواست تغییر نام بازو ثبت شد.", admin_home())
            except Exception:
                log.exception("Bot name update failed")
                send(chat, "تغییر نام بازو ناموفق بود.")
            return

        if text.startswith("/botdescription "):
            value = text.split(" ", 1)[1].strip()
            if not value:
                send(chat, "توضیحات جدید را بعد از /botdescription وارد کن.")
                return
            try:
                api.set_my_description(value)
                db.admin_log(user, "bot_description_update", "توضیحات بازو تغییر کرد")
                send(chat, "✅ درخواست تغییر توضیحات بازو ثبت شد.", admin_home())
            except Exception:
                log.exception("Bot description update failed")
                send(chat, "تغییر توضیحات بازو ناموفق بود.")
            return

        if text == "/removebotphoto":
            try:
                api.remove_my_profile_photo()
                db.admin_log(user, "bot_profile_photo_remove", "تصویر پروفایل بازو حذف شد")
                send(chat, "✅ درخواست حذف تصویر پروفایل بازو ثبت شد.", admin_home())
            except Exception:
                log.exception("Bot profile photo removal failed")
                send(chat, "حذف تصویر پروفایل بازو ناموفق بود.")
            return

        if text == "⚙️ تنظیمات کف سود":
            settings = db.get_discount_settings()
            set_admin_state(user, "admin_discount_profit_min_amount", {})
            send(chat,
                 f"تنظیمات فعلی کف سود فروشگاه\nحداقل سود مبلغی: {money(settings['min_profit_amount'])}\n"
                 f"حداقل حاشیه سود: {settings['min_margin_bps'] / 100:.2f}٪\n\n"
                 "حداقل سود مبلغی جدید را به تومان وارد کن. ۰ یعنی بدون حداقل سود مبلغی.")
            return

        if text == "📊 ورود قیمت خرید از اکسل":
            set_admin_state(user, "admin_cost_price_import", {})
            send(chat, "دو ستون شناسه تنوع و قیمت خرید را از Excel کپی و اینجا ارسال کن. هر ردیف: شناسه<TAB>قیمت خرید (تومان). ردیف عنوان ستون را هم می‌توانی بفرستی.")
            return


        if text == "🏷 مدیریت تخفیف‌ها":
            show_discount_admin(chat)
            return

        if text == "📊 گزارش عملکرد تخفیف‌ها":
            show_discount_report(chat)
            return

        if text == "📥 ثبت محصول با کپشن":
            begin_product_intake(user, chat)
            return
        if text in (
            "🔴 خاموش کردن ربات",
            "🟢 روشن کردن ربات"
        ):
            enabled = not bot_is_enabled()
            set_bot_enabled(enabled)

            if enabled:
                message_text = "🟢 ربات با موفقیت فعال شد."
            else:
                message_text = "🔴 ربات غیرفعال شد."

            send(chat, message_text, admin_home())
            return
        
        if text == "➕ افزودن محصول":
            db.set_state(
                user,
                "admin_add_title",
                {}
            )

            send(
                chat,
                "نام محصول جدید را وارد کنید:"
            )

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
                "📊 گزارش فروش\n\n"
                f"تعداد سفارش‌ها: "
                f"{report.get('orders_count', 0)}\n"
                f"مجموع فروش: "
                f"{money(report.get('sales_total', 0))}",
                admin_home()
            )

            return

        if text == "💳 تنظیمات پرداخت":
            db.set_state(
                user,
                "admin_payment",
                {}
            )

            send(
                chat,
                "اطلاعات پرداخت جدید را ارسال کنید:"
            )

            return

        if text == "🚚 تنظیمات ارسال":
            show_shipping_settings(chat)
            return

        if text == "📢 انتشار پیام عمومی":
            start_broadcast(
                user,
                chat
            )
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

            db.admin_log(
                user,
                "admin_logout",
                "خروج از مدیریت"
            )

            send(
                chat,
                "از پنل مدیریت خارج شدید.",
                main_menu()
            )

            return

    # ----------------------------------------------
    # مشتری
    # ----------------------------------------------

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
                f"مبلغ: "
                f"{money(order.get('final_total') or order.get('total'))}\n"
                f"وضعیت پرداخت: "
                f"{order.get('payment_status', '-')}"
            )

        return

    if text == "👤 پروفایل":
        show_customer_profile(
            user,
            chat
        )
        return

    if text == "🔎 جستجو":
        send(
            chat,
            "قابلیت جستجو هنوز تکمیل نشده است."
        )
        return

    if text == "⭐ علاقه‌مندی‌ها":
        send(
            chat,
            "فهرست علاقه‌مندی‌ها هنوز تکمیل نشده است."
        )
        return

    if text == "🤝 پشتیبانی":
        db.set_state(
            user,
            "support",
            {}
        )

        send(
            chat,
            "🎧 پشتیبانی\n\n"
            "پیامتان را ارسال کنید ، شنوای نظر همه عزیزان هستیم. \n"
            "برای لغو، /cancel را بفرستید."
        )

        return

    send(
        chat,
        "از منوی زیر استفاده کنید.",
        main_menu()
    )


# ==================================================
# Callback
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


    if data in ("product_intake_confirm", "product_intake_cancel"):
        if not admin_required(user):
            clear_state(user)
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return

        state, payload = state_payload(user)
        if state != "admin_product_intake_preview":
            send(chat, "پیش‌نمایش منقضی شده است. دوباره محصول را ثبت کن.")
            return

        if data == "product_intake_cancel":
            clear_state(user)
            send(chat, "ثبت محصول لغو شد.", admin_home())
            return

        parsed = payload.get("parsed") or {}
        try:
            product_id = db.create_product_from_intake(
                title=parsed.get("title") or "محصول جدید",
                description=payload.get("caption") or "",
                original_caption=payload.get("caption") or "",
                category=parsed.get("category") or "other",
                attributes=parsed.get("attributes") or {},
                variant_title="کل ست" if payload.get("bundle_components") else "پیش‌فرض",
                price=payload.get("price"),
                stock=payload.get("stock", 0),
                image_file_ids=payload.get("images") or [],
                bundle_components=payload.get("bundle_components") or None
            )
        except Exception:
            log.exception("Caption product intake save failed")
            send(chat, "ثبت محصول انجام نشد. اطلاعات را بررسی و دوباره تلاش کن.")
            return

        clear_state(user)
        db.admin_log(user, "add_product_from_caption", f"product_id={product_id}")
        send(
            chat,
            f"✅ محصول «{parsed.get('title') or 'محصول جدید'}» با {len(payload.get('images') or [])} تصویر ثبت شد."
            "کپشن اصلی بدون تغییر ذخیره شد. برای اصلاح قیمت و موجودی، از مدیریت تنوع‌ها استفاده کن.",
            admin_home()
        )
        return

    # ----------------------------------------------
    # عمومی
    # ----------------------------------------------



    if data.startswith("campaign_hub_join:"):
        raffle_id = safe_int(data.split(":", 1)[1])
        try:
            joined = campaign_hub.register_raffle_entry(raffle_id, user, str(callback.get("from", {}).get("first_name") or ""))
            send(chat, "ثبت‌نامت در قرعه‌کشی انجام شد." if joined else "ثبت‌نام انجام نشد؛ شاید قبلاً ثبت‌نام کرده‌ای یا مهلت/وضعیت قرعه‌کشی پایان یافته است.")
        except Exception:
            log.exception("Raffle registration failed")
            send(chat, "ثبت‌نام در قرعه‌کشی فعلاً ممکن نیست.")
        return

    if data == "campaign_hub_home":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        show_campaign_hub(chat)
        return
    if data == "campaign_hub_calendar":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        show_campaign_hub_calendar(chat)
        return
    if data == "campaign_hub_raffles":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        show_campaign_hub_raffles(chat)
        return

    if data == "campaign_hub_report":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        show_discount_report(chat)
        return
    if data == "campaign_hub_post_new":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        set_admin_state(user, "admin_campaign_post_text", {})
        send(chat, "متن پیام تبلیغاتی را وارد کن. پیام پس از رسیدن زمان تعیین‌شده در کانال منتشر می‌شود:")
        return
    if data == "campaign_hub_scheduled":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        show_campaign_hub_scheduled(chat)
        return
    if data == "campaign_hub_raffle_new":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        set_admin_state(user, "admin_campaign_raffle_title", {})
        send(chat, "عنوان قرعه‌کشی را وارد کن:")
        return
    if data.startswith("campaign_hub_close:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        raffle_id = safe_int(data.split(":", 1)[1])
        send(chat, "قرعه‌کشی بسته شد." if campaign_hub.close_raffle(raffle_id) else "قرعه‌کشی باز پیدا نشد.",
             inline([[{"text": "🎁 بازگشت", "callback_data": "campaign_hub_raffles"}]]))
        return
    if data.startswith("campaign_hub_draw:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        raffle_id = safe_int(data.split(":", 1)[1])
        try:
            winner = campaign_hub.draw_raffle_winner(raffle_id)
            db.admin_log(user, "campaign_raffle_draw", f"raffle_id={raffle_id};entry_id={winner['id']};user_id={winner['user_id']}")
            send(chat, f"🎉 نتیجه قرعه‌کشی #{raffle_id}\nشناسه برنده: {winner['user_id']}\nنام ثبت‌شده: {winner.get('display_name') or '-'}",
                 inline([[{"text": "🎁 بازگشت", "callback_data": "campaign_hub_raffles"}]]))
        except Exception as exc:
            send(chat, f"قرعه‌کشی انجام نشد: {str(exc)[:180]}",
                 inline([[{"text": "🎁 بازگشت", "callback_data": "campaign_hub_raffles"}]]))
        return
    if data.startswith("campaign_hub_post_cancel:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        post_id = safe_int(data.split(":", 1)[1])
        send(chat, "پست زمان‌بندی‌شده لغو شد." if campaign_hub.cancel_scheduled_post(post_id) else "این پست دیگر قابل لغو نیست.",
             inline([[{"text": "🗓 بازگشت", "callback_data": "campaign_hub_scheduled"}]]))
        return

    # -------------------------------------------------
    # استودیو محتوای کمپین
    # -------------------------------------------------
    if data == "campaign_studio_home":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        clear_state(user)
        show_campaign_studio_campaigns(chat)
        return

    if data.startswith("campaign_studio_page:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        show_campaign_studio_campaigns(chat, safe_int(data.split(":", 1)[1]))
        return

    if data.startswith("campaign_studio_select:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        campaign_id = safe_int(data.split(":", 1)[1])
        if not campaign_id:
            send(chat, "شناسه کمپین معتبر نیست.")
            return
        show_campaign_studio_items(chat, campaign_id)
        return

    if data.startswith("campaign_studio_items:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        parts = data.split(":")
        campaign_id = safe_int(parts[1]) if len(parts) > 1 else 0
        page = safe_int(parts[2], 0) if len(parts) > 2 else 0
        if not campaign_id:
            send(chat, "شناسه کمپین معتبر نیست.")
            return
        show_campaign_studio_items(chat, campaign_id, page)
        return

    if data.startswith("campaign_studio_item:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        parts = data.split(":")
        campaign_id = safe_int(parts[1]) if len(parts) > 1 else 0
        index = safe_int(parts[2], -1) if len(parts) > 2 else -1
        if not campaign_id or index < 0:
            send(chat, "محصول انتخاب‌شده معتبر نیست.")
            return
        payload = {"campaign_id": campaign_id, "index": index, "custom_image_file_id": ""}
        db.set_state(user, "admin_campaign_studio", payload)
        send_campaign_studio_preview(user, chat, payload)
        return

    if data in ("campaign_studio_prev", "campaign_studio_next"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_campaign_studio":
            send(chat, "این مرحله منقضی شده است.")
            return
        payload["index"] = max(0, int(payload.get("index", 0)) + (-1 if data.endswith("prev") else 1))
        payload["custom_image_file_id"] = ""
        send_campaign_studio_preview(user, chat, payload)
        return

    if data == "campaign_studio_image":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state not in ("admin_campaign_studio", "admin_campaign_studio_wait_image"):
            send(chat, "ابتدا یک محصول را از استودیو انتخاب کن.")
            return
        db.set_state(user, "admin_campaign_studio_wait_image", payload)
        send(chat, "تصویر نهایی ساخته‌شده با هوش مصنوعی را همین‌جا به‌صورت عکس بفرست. برای لغو این مرحله /cancel را ارسال کن.")
        return

    if data == "campaign_studio_publish":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_campaign_studio" or not payload.get("custom_image_file_id"):
            send(chat, "ابتدا تصویر ساخته‌شده را ارسال و پیش‌نمایش آن را بررسی کن.")
            return
        db.set_state(user, "admin_campaign_studio_publish_confirm", payload)
        send(chat, "تصویر و اطلاعات همین محصول در کانال منتشر شود؟",
             inline([[{"text": "✅ تأیید انتشار", "callback_data": "campaign_studio_publish_confirm", "style": "success"}],
                     [{"text": "↩️ بازگشت", "callback_data": "campaign_studio_publish_cancel"}]]))
        return

    if data == "campaign_studio_publish_confirm":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_campaign_studio_publish_confirm":
            send(chat, "تأیید انتشار منقضی شده است.")
            return
        db.set_state(user, "admin_campaign_studio", payload)
        if publish_campaign_studio_item(user, chat, payload):
            campaign_id = safe_int(payload.get("campaign_id"))
            page = max(0, int(payload.get("index", 0)) // 8)
            clear_state(user)
            show_campaign_studio_items(chat, campaign_id, page)
        return

    if data == "campaign_studio_publish_cancel":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state == "admin_campaign_studio_publish_confirm":
            db.set_state(user, "admin_campaign_studio", payload)
            send_campaign_studio_preview(user, chat, payload)
        return

    if data == "campaign_studio_queue":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        clear_state(user)
        show_campaign_studio_queue(chat)
        return

    if data.startswith("campaign_studio_queue_page:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        show_campaign_studio_queue(chat, safe_int(data.split(":", 1)[1], 0))
        return

    if data.startswith("campaign_studio_queue_caption:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        queue_id = safe_int(data.split(":", 1)[1])
        entry = db.get_campaign_studio_queue_item(queue_id, ready_only=True) if queue_id else None
        if not entry:
            send(chat, "این تصویر برای ویرایش کپشن در دسترس نیست.")
            return
        db.set_state(user, "admin_campaign_studio_queue_caption", {"queue_id": queue_id})
        existing = str(entry.get("custom_caption") or "").strip()
        send(chat, "کپشن اختصاصی این تصویر را بفرست. حداکثر ۱۰۰۰ نویسه.\nبرای بازگشت به کپشن خودکار بنویس: حذف کپشن\nبرای لغو: /cancel\n\nکپشن فعلی:\n" + (existing or "کپشن پیش‌فرض کمپین"))
        return

    if data.startswith("campaign_studio_queue_publish_one:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        queue_id = safe_int(data.split(":", 1)[1])
        entry = db.get_campaign_studio_queue_item(queue_id, ready_only=True) if queue_id else None
        if not entry:
            send(chat, "این تصویر آماده انتشار نیست.")
            return
        db.set_state(user, "admin_campaign_studio_queue_one_confirm", {"queue_id": queue_id})
        item = entry.get("item") or {}
        caption_note = "کپشن اختصاصی ثبت‌شده استفاده می‌شود." if entry.get("custom_caption") else "کپشن پیش‌فرض کمپین استفاده می‌شود."
        send(chat, f"فقط تصویر «{item.get('product_title') or 'محصول'}» در کانال منتشر شود؟\n{caption_note}", inline([[{"text": "✅ تأیید انتشار همین تصویر", "callback_data": "campaign_studio_queue_publish_one_confirm"}], [{"text": "↩️ انصراف", "callback_data": "campaign_studio_queue_publish_one_cancel"}]]))
        return

    if data == "campaign_studio_queue_publish_one_confirm":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_campaign_studio_queue_one_confirm":
            send(chat, "تأیید انتشار منقضی شده است.")
            return
        clear_state(user)
        publish_campaign_studio_queue_item(user, chat, payload.get("queue_id"))
        return

    if data == "campaign_studio_queue_publish_one_cancel":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        clear_state(user)
        show_campaign_studio_queue(chat)
        return

    if data == "campaign_studio_queue_reset":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        counts = {
            "ready": db.count_campaign_studio_queue(status="ready"),
            "published": db.count_campaign_studio_queue(status="published"),
        }
        db.set_state(user, "admin_campaign_studio_queue_reset_confirm", counts)
        send(chat,
             "⚠️ ریست کامل صف انتشار؟\n\n"
             f"آماده انتشار: {counts['ready']}\nمنتشرشده: {counts['published']}\n\n"
             "با تأیید، تمام رکوردهای صف و کپشن‌های ذخیره‌شده حذف می‌شوند.\n"
             "این کار پست‌های قبلی کانال یا اطلاعات محصولات را حذف نمی‌کند و قابل بازگشت نیست.",
             inline([[{"text": "🗑 بله، ریست کامل صف", "callback_data": "campaign_studio_queue_reset_confirm"}],
                     [{"text": "↩️ انصراف", "callback_data": "campaign_studio_queue_reset_cancel"}]]))
        return

    if data == "campaign_studio_queue_reset_confirm":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, _ = state_payload(user)
        if state != "admin_campaign_studio_queue_reset_confirm":
            send(chat, "درخواست ریست منقضی شده است؛ برای امنیت دوباره اقدام کن.")
            return
        clear_state(user)
        counts = db.reset_campaign_studio_queue()
        db.admin_log(user, "campaign_studio_queue_reset", f"ready={counts['ready']};published={counts['published']};total={counts['total']}")
        send(chat,
             "✅ صف انتشار کاملاً ریست شد.\n\n"
             f"رکوردهای آماده حذف‌شده: {counts['ready']}\n"
             f"رکوردهای منتشرشده حذف‌شده: {counts['published']}\n\n"
             "پست‌های منتشرشده در کانال و اطلاعات محصولات دست‌نخورده باقی مانده‌اند.",
             inline([[{"text": "🗂 مشاهده صف خالی", "callback_data": "campaign_studio_queue"}]]))
        return

    if data == "campaign_studio_queue_reset_cancel":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, _ = state_payload(user)
        if state == "admin_campaign_studio_queue_reset_confirm":
            clear_state(user)
        show_campaign_studio_queue(chat)
        return

    if data == "campaign_studio_queue_publish_all":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        ready = db.count_campaign_studio_queue(status="ready")
        if not ready:
            send(chat, "مورد آماده انتشاری وجود ندارد.")
            return
        db.set_state(user, "admin_campaign_studio_queue_confirm", {})
        send(chat, f"آیا {ready} تصویر آماده را با اطلاعات فعلی کمپین‌ها در کانال منتشر می‌کنی؟ موارد نامعتبر رد می‌شوند.",
             inline([[{"text": "✅ تأیید انتشار همه", "callback_data": "campaign_studio_queue_publish_confirm"}],
                     [{"text": "↩️ انصراف", "callback_data": "campaign_studio_queue_publish_cancel"}]]))
        return

    if data == "campaign_studio_queue_publish_confirm":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, _ = state_payload(user)
        if state != "admin_campaign_studio_queue_confirm":
            send(chat, "تأیید انتشار منقضی شده است.")
            return
        clear_state(user)
        publish_campaign_studio_queue(user, chat)
        return

    if data == "campaign_studio_queue_publish_cancel":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        clear_state(user)
        show_campaign_studio_queue(chat)
        return

    if data == "campaign_studio_close":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        clear_state(user)
        show_discount_admin(chat)
        return

    # انتخاب‌های مرحله‌ای قانون تخفیف
    if data == "discount_quick_create":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        set_admin_state(user, "admin_discount_quick_title", {})
        send(chat, "نام تخفیف را بنویس؛ مثلاً تخفیف آخر هفته.\nبرای لغو: /cancel")
        return

    if data.startswith("discount_quick_type:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_quick_type":
            send(chat, "این مرحله منقضی شده است.")
            return
        kind = data.split(":", 1)[1]
        if kind not in ("percent", "fixed"):
            send(chat, "نوع تخفیف نامعتبر است.")
            return
        payload["discount_type"] = kind
        db.set_state(user, "admin_discount_quick_amount", payload)
        prompt = "درصد تخفیف را بنویس؛ مثلاً ۱۵." if kind == "percent" else "مبلغ تخفیف را به تومان بنویس."
        send(chat, prompt + "\nبرای لغو: /cancel")
        return

    if data.startswith("discount_quick_scope:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_quick_scope":
            send(chat, "این مرحله منقضی شده است.")
            return
        scope = data.split(":", 1)[1]
        if scope not in ("all", "cart", "shipping", "product", "category"):
            send(chat, "محدوده تخفیف نامعتبر است.")
            return
        payload["scope"] = "product" if scope == "all" else scope
        if scope == "all":
            payload["quick_all_products"] = True
            payload["target_ids"] = [str(p["id"]) for p in db.list_products(active_only=True)]
            if not payload["target_ids"]:
                send(chat, "هنوز محصول فعالی برای اعمال تخفیف وجود ندارد.")
                return
            db.set_state(user, "admin_discount_quick_preview", payload)
            send(chat, discount_quick_preview_text(payload),
                 inline([[{"text":"✅ تأیید و فعال‌سازی","callback_data":"discount_quick_confirm","style":"success"}],
                         [{"text":"❌ لغو","callback_data":"discount_quick_cancel","style":"danger"}]]))
        elif scope in ("product", "category"):
            payload["target_ids"] = []
            db.set_state(user, "admin_discount_rule_targets", payload)
            send(chat, "موارد مشمول را انتخاب کن و سپس «پایان انتخاب» را بزن.",
                 discount_target_picker(payload))
        else:
            payload["target_ids"] = []
            db.set_state(user, "admin_discount_quick_preview", payload)
            send(chat, discount_quick_preview_text(payload),
                 inline([[{"text":"✅ تأیید و فعال‌سازی","callback_data":"discount_quick_confirm","style":"success"}],
                         [{"text":"❌ لغو","callback_data":"discount_quick_cancel","style":"danger"}]]))
        return

    if data == "discount_quick_confirm":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_quick_preview":
            send(chat, "پیش‌نمایش تخفیف منقضی شده است.")
            return
        try:
            campaign_id = db.create_discount_campaign(
                payload["title"], starts_at="", ends_at="", allow_stacking=False,
                max_uses=0, max_uses_per_customer=0
            )
            scope = payload["scope"]
            targets = [(scope, str(x)) for x in payload.get("target_ids", [])]
            rule_id = db.create_discount_rule(
                campaign_id, payload["title"], payload["discount_type"],
                payload["discount_value"], scope, 0, 0, 0,
                False, False, False, targets
            )
            payload.update({"campaign_id": campaign_id, "rule_id": rule_id, "scheduled": False})
            finish_discount_campaign(user, chat, payload)
        except Exception as exc:
            if "campaign_id" in locals():
                db.set_discount_campaign_status(campaign_id, "archived")
            send(chat, f"ثبت تخفیف ناموفق بود: {exc}")
        return

    if data == "discount_quick_cancel":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        clear_state(user)
        send(chat, "ساخت تخفیف لغو شد؛ تغییری ثبت نشد.", admin_home())
        return

    if data.startswith("discount_management_guide:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        page = safe_int(data.split(":", 1)[1])
        show_discount_management_guide(chat, page)
        return

    if data == "discount_campaigns":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        show_discount_campaigns(chat)
        return

    if data == "discount_profit_settings":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        set_admin_state(user, "admin_discount_profit_min_amount", {})
        send(chat, "حداقل سود مبلغی فروشگاه را به تومان وارد کن.")
        return

    if data.startswith("discount_rule_type:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_rule_type":
            send(chat, "این مرحله منقضی شده است.")
            return
        kind = data.split(":", 1)[1]
        if kind not in ("percent", "fixed"):
            send(chat, "نوع تخفیف نامعتبر است.")
            return
        payload["discount_type"] = kind
        db.set_state(user, "admin_discount_rule_amount", payload)
        send(chat, "مقدار تخفیف را وارد کن:\nبرای تخفیف درصدی، درصد معمولی بنویس؛ مثلاً ۱۵ برای ۱۵٪.\nبرای مبلغ ثابت، مبلغ را به تومان وارد کن.")
        return

    if data.startswith("discount_rule_scope:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_rule_scope":
            send(chat, "این مرحله منقضی شده است.")
            return
        scope = data.split(":", 1)[1]
        if scope not in ("cart", "shipping", "product", "variant", "category"):
            send(chat, "محدوده تخفیف نامعتبر است.")
            return
        payload["scope"] = scope
        discount_rule_start_next(user, chat, payload)
        return

    if data.startswith("discount_target_variant_product:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_rule_targets" or payload.get("scope") != "variant":
            send(chat, "مرحله انتخاب تنوع منقضی شده است.")
            return
        product_id = safe_int(data.split(":", 1)[1])
        product = db.get_product(product_id)
        if not product:
            send(chat, "محصول پیدا نشد.")
            return
        payload["target_product_id"] = product_id
        db.set_state(user, "admin_discount_rule_targets", payload)
        send(chat, f"تنوع‌های محصول «{product.get('title', '')}» را انتخاب کن:",
             discount_target_picker(payload))
        return

    if data == "discount_target_variant_back":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_rule_targets":
            send(chat, "مرحله انتخاب منقضی شده است.")
            return
        payload.pop("target_product_id", None)
        db.set_state(user, "admin_discount_rule_targets", payload)
        send(chat, "محصول موردنظر را برای انتخاب تنوع مشخص کن:", discount_target_picker(payload))
        return

    if data.startswith("discount_target_toggle:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_rule_targets":
            send(chat, "مرحله انتخاب هدف‌ها منقضی شده است.")
            return
        try:
            _, target_type, target_id = data.split(":", 2)
            if target_type != payload.get("scope"):
                raise ValueError("نوع هدف با محدوده تخفیف هماهنگ نیست.")
            target_id = str(target_id)
            selected = [str(x) for x in payload.get("target_ids", [])]
            if target_id in selected:
                selected.remove(target_id)
            else:
                selected.append(target_id)
            payload["target_ids"] = selected
            db.set_state(user, "admin_discount_rule_targets", payload)
            send(chat, f"موارد انتخاب‌شده: {len(selected)}\nبرای ادامه، «پایان انتخاب» را بزن.",
                 discount_target_picker(payload))
        except Exception:
            send(chat, "انتخاب هدف نامعتبر است.")
        return

    if data == "discount_targets_done":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_rule_targets":
            send(chat, "مرحله انتخاب هدف‌ها منقضی شده است.")
            return
        if not payload.get("target_ids"):
            send(chat, "حداقل یک مورد را انتخاب کن یا ساخت قانون را لغو کن.")
            return
        if payload.get("discount_type") in ("percent", "fixed") and payload.get("title") and not payload.get("campaign_id"):
            db.set_state(user, "admin_discount_quick_preview", payload)
            send(chat, discount_quick_preview_text(payload),
                 inline([[{"text":"✅ تأیید و فعال‌سازی","callback_data":"discount_quick_confirm","style":"success"}],
                         [{"text":"❌ لغو","callback_data":"discount_quick_cancel","style":"danger"}]]))
            return
        db.set_state(user, "admin_discount_rule_min_order", payload)
        send(chat, "حداقل مبلغ سفارش برای فعال‌شدن تخفیف چقدر باشد؟\nمبلغ را به تومان وارد کن؛ ۰ یعنی بدون محدودیت.")
        return

    if data.startswith("discount_rule_code:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_rule_requires_code":
            send(chat, "این مرحله منقضی شده است.")
            return
        answer = data.split(":", 1)[1]
        if answer not in ("yes", "no"):
            send(chat, "انتخاب نامعتبر است.")
            return
        payload["requires_code"] = answer == "yes"
        db.set_state(user, "admin_discount_rule_stacking", payload)
        send(chat, "آیا این تخفیف می‌تواند با تخفیف‌های دیگر ترکیب شود؟",
             inline([[{"text": "بله، ترکیب مجاز باشد", "callback_data": "discount_rule_stacking:yes"},
                      {"text": "خیر، به‌تنهایی اعمال شود", "callback_data": "discount_rule_stacking:no"}],
                     [{"text": "❌ لغو", "callback_data": "discount_rule_cancel", "style": "danger"}]]))
        return

    if data.startswith("discount_rule_stacking:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_rule_stacking":
            send(chat, "این مرحله منقضی شده است.")
            return
        answer = data.split(":", 1)[1]
        if answer not in ("yes", "no"):
            send(chat, "انتخاب نامعتبر است.")
            return
        payload["allow_stacking"] = answer == "yes"
        db.set_state(user, "admin_discount_rule_preview", payload)
        send(chat, discount_rule_preview_text(payload),
             inline([[{"text": "✅ تأیید و ثبت قانون", "callback_data": "discount_rule_confirm", "style": "success"}],
                     [{"text": "❌ لغو", "callback_data": "discount_rule_cancel", "style": "danger"}]]))
        return

    if data == "discount_rule_confirm":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_rule_preview":
            send(chat, "پیش‌نمایش قانون منقضی شده است.")
            return
        try:
            targets = [(payload["scope"], str(target_id)) for target_id in payload.get("target_ids", [])]
            rule_id = db.create_discount_rule(
                payload["campaign_id"], payload["title"], payload["discount_type"],
                payload["discount_value"], payload["scope"], payload.get("min_order_amount", 0),
                payload.get("min_quantity", 0), payload.get("max_discount", 0),
                payload.get("requires_code", False), False,
                payload.get("allow_stacking", False), targets
            )
            payload["rule_id"] = rule_id
            if payload.get("requires_code"):
                db.set_state(user, "admin_discount_code_value", payload)
                send(chat, "کد تخفیف را وارد کن.\n۳ تا ۳۲ نویسه انگلیسی، عدد یا زیرخط؛ مانند YALDA15.")
            else:
                finish_discount_campaign(user, chat, payload)
        except Exception as exc:
            send(chat, f"ثبت قانون ناموفق بود: {exc}")
        return

    if data == "discount_code_confirm":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_code_preview":
            send(chat, "پیش‌نمایش کد منقضی شده است.")
            return
        try:
            db.create_discount_code(
                payload["campaign_id"], payload["rule_id"], payload["discount_code"],
                payload.get("code_max_uses", 0), payload.get("code_max_uses_per_customer", 0)
            )
            finish_discount_campaign(user, chat, payload)
        except Exception as exc:
            send(chat, f"ثبت کد ناموفق بود: {exc}")
        return

    if data == "discount_rule_cancel":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state and state.startswith("admin_discount_"):
            campaign_id = payload.get("campaign_id")
            if campaign_id:
                db.set_discount_campaign_status(campaign_id, "archived")
            clear_state(user)
            send(chat, "ساخت قانون تخفیف لغو شد؛ کمپین ناقص بایگانی شد.", admin_home())
        else:
            send(chat, "مرحله‌ای برای لغو وجود ندارد.")
        return

    if data == "discount_profit_confirm":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_profit_confirm":
            send(chat, "پیش‌نمایش تنظیمات منقضی شده است.")
            return
        try:
            db.set_discount_settings(payload["min_profit_amount"], payload["min_margin_bps"])
            db.admin_log(user, "discount_profit_settings",
                         f"min_profit_amount={payload['min_profit_amount']};min_margin_bps={payload['min_margin_bps']}")
            clear_state(user)
            send(chat, "✅ کف سود فروشگاه ذخیره شد.", admin_home())
        except Exception as exc:
            send(chat, f"ذخیره تنظیمات ناموفق بود: {exc}")
        return

    if data == "discount_profit_cancel":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        clear_state(user)
        send(chat, "ویرایش کف سود لغو شد.", admin_home())
        return

    if data == "product_profit_confirm":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_product_profit_confirm":
            send(chat, "پیش‌نمایش تنظیمات منقضی شده است.")
            return
        try:
            ok = db.set_product_profit_floor(payload["product_id"], payload["min_profit_amount"], payload["min_margin_bps"])
            if not ok:
                raise ValueError("محصول پیدا نشد.")
            db.admin_log(user, "product_profit_floor",
                         f"product_id={payload['product_id']};min_profit_amount={payload['min_profit_amount']};min_margin_bps={payload['min_margin_bps']}")
            clear_state(user)
            send(chat, "✅ کف سود اختصاصی محصول ذخیره شد.", admin_home())
        except Exception as exc:
            send(chat, f"ذخیره کف سود محصول ناموفق بود: {exc}")
        return

    if data == "product_profit_cancel":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        clear_state(user)
        send(chat, "ویرایش کف سود محصول لغو شد.", admin_home())
        return

    if data.startswith("discount_campaign_view:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        campaign_id = safe_int(data.split(":", 1)[1])
        show_discount_campaign_detail(chat, campaign_id)
        return

    if data.startswith("discount_campaign_edit:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        campaign_id = safe_int(data.split(":", 1)[1])
        current = next((x for x in db.list_discount_campaigns() if int(x["id"]) == campaign_id), None)
        if not current or current.get("status") == "archived":
            send(chat, "کمپین پیدا نشد یا بایگانی شده است.")
            return
        payload = {"campaign_id":campaign_id,"editing":True,"original_title":current.get("title",""),
                   "original_starts_at":current.get("starts_at",""),"original_ends_at":current.get("ends_at",""),
                   "original_max_uses":current.get("max_uses",0),
                   "original_max_uses_per_customer":current.get("max_uses_per_customer",0)}
        set_admin_state(user, "admin_discount_campaign_edit_title", payload)
        send(chat, f"ویرایش کمپین #{campaign_id}\nنام فعلی: {payload['original_title']}\nنام جدید را بفرست؛ «.» یعنی حفظ فعلی. لغو: /cancel")
        return

    if data == "discount_campaign_edit_confirm":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_campaign_edit_confirm" or not payload.get("editing"):
            send(chat, "مرحله ویرایش منقضی شده است.")
            return
        try:
            ok = db.update_discount_campaign(payload["campaign_id"],payload["edit_title"],
                payload.get("edit_starts_at",""),payload.get("edit_ends_at",""),
                payload.get("edit_max_uses",0),payload.get("edit_max_uses_per_customer",0))
            if not ok: raise ValueError("کمپین پیدا نشد.")
            db.admin_log(user,"discount_campaign_edit",f"campaign_id={payload['campaign_id']}")
            clear_state(user)
            send(chat,"✅ تغییرات کمپین ذخیره شد.")
            show_discount_campaign_detail(chat, payload["campaign_id"])
        except Exception as exc:
            send(chat,f"ویرایش کمپین ناموفق بود: {exc}")
        return

    if data == "discount_campaign_edit_cancel":
        if not admin_required(user):
            send(chat,"دسترسی مدیریت معتبر نیست.")
            return
        _, payload = state_payload(user)
        clear_state(user)
        send(chat,"ویرایش لغو شد؛ اطلاعات قبلی حفظ شد.")
        show_discount_campaign_detail(chat, payload.get("campaign_id"))
        return

    if data.startswith("discount_campaign_archive:"):
        if not admin_required(user):
            send(chat,"دسترسی مدیریت معتبر نیست.")
            return
        campaign_id=safe_int(data.split(":",1)[1])
        current=next((x for x in db.list_discount_campaigns() if int(x["id"])==campaign_id),None)
        if not current or current.get("status")=="archived":
            send(chat,"کمپین پیدا نشد یا قبلاً بایگانی شده است.")
            return
        set_admin_state(user,"admin_discount_campaign_archive_confirm",{"campaign_id":campaign_id})
        send(chat,f"کمپین «{current['title']}» بایگانی شود؟\nتخفیف غیرفعال می‌شود، اما سوابق سفارش و گزارش‌ها حفظ می‌شوند.",
             inline([[{"text":"🗄 بله، بایگانی کن","callback_data":f"discount_campaign_archive_confirm:{campaign_id}","style":"danger"}],
                     [{"text":"↩️ انصراف","callback_data":"discount_campaign_archive_cancel"}]]))
        return

    if data.startswith("discount_campaign_archive_confirm:"):
        if not admin_required(user):
            send(chat,"دسترسی مدیریت معتبر نیست.")
            return
        campaign_id=safe_int(data.split(":",1)[1])
        state,payload=state_payload(user)
        if state!="admin_discount_campaign_archive_confirm" or safe_int(payload.get("campaign_id"))!=campaign_id:
            send(chat,"تأیید حذف منقضی شده است.")
            return
        if not db.set_discount_campaign_status(campaign_id,"archived"):
            send(chat,"کمپین پیدا نشد.")
            return
        db.admin_log(user,"discount_campaign_archive",f"campaign_id={campaign_id}")
        clear_state(user)
        send(chat,"✅ کمپین بایگانی شد و دیگر تخفیف آن اعمال نمی‌شود.")
        show_discount_campaign_detail(chat, campaign_id)
        return

    if data == "discount_campaign_archive_cancel":
        if not admin_required(user):
            send(chat,"دسترسی مدیریت معتبر نیست.")
            return
        _, payload = state_payload(user)
        clear_state(user)
        send(chat,"عملیات بایگانی لغو شد.")
        show_discount_campaign_detail(chat, payload.get("campaign_id"))
        return

    if data.startswith("discount_campaign_delete:"):
        if not admin_required(user):
            send(chat,"دسترسی مدیریت معتبر نیست.")
            return
        campaign_id = safe_int(data.split(":",1)[1])
        current = next((x for x in db.list_discount_campaigns() if int(x["id"]) == campaign_id), None)
        if not current:
            send(chat,"کمپین پیدا نشد یا قبلاً حذف شده است.")
            return
        set_admin_state(user,"admin_discount_campaign_delete_confirm",{"campaign_id":campaign_id})
        send(
            chat,
            f"⚠️ حذف دائمی کمپین «{current['title']}»\n\n"
            "این عملیات برگشت‌ناپذیر است و قوانین تخفیف، کدها، صف محتوای کمپین، "
            "قرعه‌کشی‌ها و پست‌های زمان‌بندی‌شده وابسته را پاک می‌کند.\n"
            "محصولات، سفارش‌ها و ریزسوابق مالی سفارش‌ها حفظ می‌شوند. "
            "پست‌های قبلاً منتشرشده در کانال نیز باقی می‌مانند.\n\n"
            "برای حذف همیشگی، تأیید نهایی را بزن.",
            inline([[{"text":"🗑 بله، برای همیشه حذف کن","callback_data":f"discount_campaign_delete_confirm:{campaign_id}","style":"danger"}],
                    [{"text":"↩️ انصراف","callback_data":"discount_campaign_delete_cancel"}]])
        )
        return

    if data.startswith("discount_campaign_delete_confirm:"):
        if not admin_required(user):
            send(chat,"دسترسی مدیریت معتبر نیست.")
            return
        campaign_id = safe_int(data.split(":",1)[1])
        state, payload = state_payload(user)
        if state != "admin_discount_campaign_delete_confirm" or safe_int(payload.get("campaign_id")) != campaign_id:
            send(chat,"تأیید حذف منقضی شده است. کمپین حذف نشد.")
            return
        try:
            result = db.delete_discount_campaign(campaign_id)
        except Exception as exc:
            clear_state(user)
            send(chat,f"حذف دائمی انجام نشد؛ هیچ تغییری ثبت نشد: {exc}")
            return
        if not result:
            clear_state(user)
            send(chat,"کمپین پیدا نشد یا قبلاً حذف شده است.")
            return
        try:
            db.admin_log(
                user,"discount_campaign_permanent_delete",
                f"campaign_id={campaign_id};title={result['title']};"
                f"rules={result['rules']};codes={result['codes']};"
                f"studio_items={result['studio_items']};raffles={result['raffles']};"
                f"scheduled_posts={result['scheduled_posts']}"
            )
        except Exception:
            log.exception("Could not write permanent campaign deletion audit log")
        clear_state(user)
        send(
            chat,
            f"🗑 کمپین «{result['title']}» برای همیشه حذف شد.\n"
            "محصولات، سفارش‌ها و سوابق مالی سفارش‌ها دست‌نخورده ماندند."
        )
        show_discount_campaigns(chat)
        return

    if data == "discount_campaign_delete_cancel":
        if not admin_required(user):
            send(chat,"دسترسی مدیریت معتبر نیست.")
            return
        _, payload = state_payload(user)
        clear_state(user)
        send(chat,"حذف دائمی لغو شد؛ هیچ اطلاعاتی تغییر نکرد.")
        show_discount_campaign_detail(chat, payload.get("campaign_id"))
        return

    if data.startswith("discount_campaign_restore:"):
        if not admin_required(user):
            send(chat,"دسترسی مدیریت معتبر نیست.")
            return
        campaign_id=safe_int(data.split(":",1)[1])
        current=next((x for x in db.list_discount_campaigns() if int(x["id"])==campaign_id),None)
        if not current or current.get("status")!="archived":
            send(chat,"کمپین بایگانی‌شده پیدا نشد.")
            return
        db.set_discount_campaign_status(campaign_id,"paused")
        db.admin_log(user,"discount_campaign_restore",f"campaign_id={campaign_id}")
        send(chat,"کمپین بازگردانی شد و در وضعیت متوقف قرار گرفت.")
        show_discount_campaign_detail(chat, campaign_id)
        return

    if data == "discount_campaign_create":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        set_admin_state(user, "admin_discount_campaign_title", {})
        send(chat, "نام کمپین تخفیف چیست؟\nنام را بفرست.\nبرای لغو در هر مرحله /cancel را بفرست.")
        return

    if data == "discount_campaign_confirm":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, payload = state_payload(user)
        if state != "admin_discount_campaign_confirm":
            send(chat, "مرحله ساخت کمپین منقضی شده است. دوباره شروع کن.")
            return
        try:
            campaign_id = db.create_discount_campaign(
                payload["title"], starts_at=payload.get("starts_at", ""),
                ends_at=payload.get("ends_at", ""), allow_stacking=True,
                max_uses=payload.get("max_uses", 0),
                max_uses_per_customer=payload.get("max_uses_per_customer", 0)
            )
            payload.update({"campaign_id": campaign_id, "scheduled": bool(payload.get("starts_at"))})
            db.set_state(user, "admin_discount_rule_type", payload)
            send(chat, "✅ کمپین ثبت شد. حالا نوع تخفیف را انتخاب کن:", discount_rule_type_keyboard())
        except Exception as exc:
            send(chat, f"ثبت کمپین ناموفق بود: {exc}")
        return

    if data == "discount_campaign_cancel":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        state, _ = state_payload(user)
        if state == "admin_discount_campaign_confirm":
            clear_state(user)
            send(chat, "ساخت کمپین لغو شد؛ چیزی ثبت نشد.")
            show_discount_admin(chat)
        else:
            send(chat, "مرحله ساخت کمپین پیدا نشد.")
        return

    if data == "discount_admin":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        show_discount_admin(chat)
        return
    if data == "discount_report":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        show_discount_report(chat)
        return
    if data.startswith("discount_campaign_toggle:"):
        if not admin_required(user):
            send(chat,"دسترسی مدیریت معتبر نیست.")
            return
        campaign_id=safe_int(data.split(":",1)[1])
        current=next((x for x in db.list_discount_campaigns() if int(x["id"])==campaign_id),None)
        if not current:
            send(chat,"کمپین پیدا نشد.")
            return
        status="paused" if current["status"] in ("active","scheduled") else "active"
        db.set_discount_campaign_status(campaign_id,status)
        db.admin_log(user,"discount_campaign_status",f"campaign_id={campaign_id};status={status}")
        show_discount_campaign_detail(chat, campaign_id)
        return


    if data == "menu":
        send(
            chat,
            "منوی اصلی:",
            main_menu()
        )
        return

    if data == "cancel":
        state, _ = state_payload(user)

        if state == "receipt":
            send(
                chat,
                "برای تکمیل سفارش باید رسید را ارسال کنید."
            )
            return

        clear_state(user)

        send(
            chat,
            "عملیات لغو شد.",
            main_menu()
        )

        return

    if data == "profile_edit":
        begin_profile_edit(
            user,
            chat
        )
        return

    state, _ = state_payload(user)

    if state == "receipt":
        send(
            chat,
            "ابتدا رسید سفارش را ارسال کنید."
        )
        return

    # ----------------------------------------------
    # دسته‌بندی محصول
    # ----------------------------------------------

    if data.startswith("add_category:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return

        category = data.split(":", 1)[1]

        if category not in CATEGORY_NAMES:
            send(chat, "دسته‌بندی نامعتبر است.")
            return

        state, payload = state_payload(user)

        if state != "admin_add_category":
            send(chat, "این عملیات دیگر معتبر نیست.")
            return

        payload["category"] = category

        db.set_state(
            user,
            "admin_add_description",
            payload
        )

        send(
            chat,
            "توضیحات محصول را وارد کنید.\n\n"
            "برای بدون توضیح، - بفرستید."
        )

        return

    # ----------------------------------------------
    # محصول
    # ----------------------------------------------

    if data.startswith("product:"):
        try:
            product_id = int(
                data.split(":", 1)[1]
            )

            show_product(
                chat,
                product_id
            )

        except (ValueError, IndexError):
            send(chat, "محصول نامعتبر است.")

        return

    # ----------------------------------------------
    # تنوع مشتری
    # ----------------------------------------------

    if data.startswith("variant:"):
        try:
            variant_id = int(
                data.split(":", 1)[1]
            )

            item = db.get_variant(
                variant_id
            )

            if not item or not item.get("active"):
                send(chat, "این تنوع در دسترس نیست.")
                return

            product = db.get_product(
                item["product_id"]
            )

            if not product or not product.get("active"):
                send(chat, "این محصول در دسترس نیست.")
                return

            if safe_int(item.get("stock")) <= 0:
                send(
                    chat,
                    "موجودی این تنوع تمام شده است."
                )
                return

            attrs = variant_attributes_text(item)

            text = (
                f"🧩 {item['title']}\n"
                f"💰 قیمت: {money(item['price'])}\n"
                f"📦 موجودی: {item['stock']}\n"
            )

            if attrs:
                text += (
                    f"\n📋 ویژگی‌های این تنوع:\n"
                    f"{attrs}\n"
                )

            text += "\nتعداد را انتخاب کنید:"

            send(
                chat,
                text,
                quantities(variant_id)
            )

        except (ValueError, IndexError):
            send(chat, "تنوع نامعتبر است.")

        return

    # ----------------------------------------------
    # تعداد
    # ----------------------------------------------

    if data.startswith("qty:"):
        try:
            _, variant_id, quantity = data.split(":")

            variant_id = int(variant_id)
            quantity = int(quantity)

            if quantity < 1 or quantity > 9:
                send(chat, "تعداد نامعتبر است.")
                return

            item = db.get_variant(
                variant_id
            )

            if not item or not item.get("active"):
                send(chat, "این تنوع در دسترس نیست.")
                return

            if quantity > safe_int(
                item.get("stock")
            ):
                send(chat, "موجودی کافی نیست.")
                return

            send(
                chat,
                f"تعداد: {quantity}\n"
                f"قیمت: "
                f"{money(item['price'] * quantity)}",
                inline([
                    [{
                        "text": "🛒 افزودن به سبد",
                        "callback_data":
                            f"add:{variant_id}:{quantity}"
                    }],
                    [{
                        "text": "🔙 بازگشت",
                        "callback_data":
                            f"variant:{variant_id}"
                    }]
                ])
            )

        except (ValueError, IndexError):
            send(chat, "درخواست نامعتبر است.")

        return

    # ----------------------------------------------
    # سبد
    # ----------------------------------------------

    if data.startswith("add:"):
        try:
            _, variant_id, quantity = data.split(":")

            variant_id = int(variant_id)
            quantity = int(quantity)

            item = db.get_variant(
                variant_id
            )

            if not item or not item.get("active"):
                send(chat, "این تنوع دیگر موجود نیست.")
                return

            if quantity > safe_int(
                item.get("stock")
            ):
                send(chat, "موجودی کافی نیست.")
                return

            db.add_cart(
                user,
                variant_id,
                quantity
            )

            send(
                chat,
                "✅ محصول به سبد خرید اضافه شد.",
                main_menu()
            )

        except ValueError as exc:
            send(chat, str(exc))

        except Exception:
            log.exception("Add to cart failed")
            send(chat, "افزودن به سبد خرید ناموفق بود.")

        return

    if data == "discount_code":
        db.set_state(user, "discount_code_input", {})
        send(chat, "کد تخفیف را ارسال کن. برای لغو /cancel را بفرست.")
        return
    if data == "discount_remove":
        db.remove_cart_discount_code(user)
        send(chat, "کد تخفیف از سبد حذف شد.")
        show_cart(user, chat)
        return

    if data == "checkout":
        start_checkout(
            user,
            chat
        )
        return

    if data.startswith("shipping:"):
        shipping = data.split(":", 1)[1]

        if shipping not in (
            "post",
            "tipax"
        ):
            send(chat, "روش ارسال نامعتبر است.")
            return

        begin_name(
            user,
            chat,
            shipping
        )

        return

    if data == "cart_clear":
        db.clear_cart(user)

        send(
            chat,
            "سبد خرید خالی شد.",
            main_menu()
        )

        return

    # ----------------------------------------------
    # پشتیبانی
    # ----------------------------------------------

    if data.startswith("support_reply:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return

        customer_id = safe_int(
            data.split(":", 1)[1]
        )

        set_admin_state(
            user,
            "admin_support_reply",
            {"customer_id": customer_id}
        )

        send(
            chat,
            f"💬 پاسخ مشتری {customer_id} را ارسال کنید."
        )

        return

    # ----------------------------------------------
    # انتشار عمومی
    # ----------------------------------------------

    if data == "broadcast_confirm":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return

        state, payload = state_payload(user)

        if state != "admin_broadcast_confirm":
            send(
                chat,
                "این پیش‌نمایش دیگر معتبر نیست.",
                admin_home()
            )
            return

        execute_broadcast(
            user,
            chat,
            payload
        )

        return

    if data == "broadcast_cancel":
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return

        clear_state(user)

        send(
            chat,
            "❌ انتشار لغو شد.",
            admin_home()
        )

        return

    # ==================================================
    # مدیریت
    # ==================================================

    admin_prefixes = (
        "admin_home",
        "admin_guide:",
        "admin_products",
        "admin_out_stock:",
        "admin_missing_cost:",
        "admin_product:",
        "publish_product:",
        "admin_variant:",
        "edit_product:",
        "edit_product_attrs:",
        "edit_variants:",
        "variant_title:",
        "variant_price:",
        "variant_cost_price:",
        "variant_stock:",
        "variant_attrs:",
        "add_variant:",
        "toggle_product:",
        "confirm:",
        "approve:",
        "reject:",
        "shipping_edit:",
        "bot_identity_info",
        "bot_identity_name",
        "bot_identity_description",
        "bot_identity_remove_photo",
        "bot_identity_remove_photo_confirm",
        "channel_menu",
        "channel_info",
        "channel_members",
        "channel_title",
        "channel_description",
        "channel_pin",
        "channel_edit",
        "channel_delete",
        "channel_delete_confirm",
        "channel_delete_cancel"
    )

    if data.startswith(admin_prefixes):
        if not admin_required(user):
            send(
                chat,
                "دسترسی مدیریت معتبر نیست."
            )
            return

    if data == "channel_menu":
        show_admin_channel_menu(chat)
        return
    if data == "channel_info":
        show_admin_channel_info(chat)
        return
    if data == "channel_members":
        show_admin_channel_members(chat)
        return
    if data == "channel_title":
        set_admin_state(user, "admin_channel_title", {})
        send(chat, "نام جدید کانال را وارد کن (۱ تا ۱۲۸ نویسه):")
        return
    if data == "channel_description":
        set_admin_state(user, "admin_channel_description", {})
        send(chat, "توضیحات جدید کانال را وارد کن. برای پاک‌کردن توضیحات، فقط «-» بفرست:")
        return
    if data == "channel_pin":
        set_admin_state(user, "admin_channel_pin_id", {})
        send(chat, "شناسه عددی پیام کانال را برای سنجاق‌کردن وارد کن:")
        return
    if data == "channel_edit":
        set_admin_state(user, "admin_channel_edit_id", {})
        send(chat, "شناسه عددی پیام کانال را برای ویرایش وارد کن:")
        return
    if data == "channel_delete":
        set_admin_state(user, "admin_channel_delete_id", {})
        send(chat, "شناسه عددی پیام کانال را برای حذف وارد کن. این عملیات قابل بازگشت نیست:")
        return
    if data == "channel_delete_confirm":
        state, payload = state_payload(user)
        if state != "admin_channel_delete_confirm":
            send(chat, "درخواست حذف معتبر نیست یا منقضی شده است.")
            return
        message_id = safe_int(payload.get("message_id"))
        try:
            api.delete_message(config.CHANNEL_ID, message_id)
            db.admin_log(user, "channel_delete", f"message_id={message_id}")
            clear_state(user)
            send(chat, "✅ پیام حذف شد.", inline([[{"text": "🔙 مدیریت کانال", "callback_data": "channel_menu"}]]))
        except Exception as exc:
            log.exception("Channel message delete failed")
            send(chat, f"❌ حذف پیام انجام نشد. شناسه و دسترسی ربات را بررسی کن.\\n{str(exc)[:180]}")
        return
    if data == "channel_delete_cancel":
        clear_state(user)
        send(chat, "حذف پیام لغو شد.", inline([[{"text": "🔙 مدیریت کانال", "callback_data": "channel_menu"}]]))
        return

    if data == "bot_identity_info":
        show_bot_identity(chat)
        return

    if data == "bot_identity_name":
        set_admin_state(user, "admin_bot_name_input", {})
        send(chat, "نام جدید ربات را ارسال کن:", bot_identity_menu())
        return

    if data == "bot_identity_description":
        set_admin_state(user, "admin_bot_description_input", {})
        send(chat, "توضیحات جدید ربات را ارسال کن:", bot_identity_menu())
        return

    if data == "bot_identity_remove_photo":
        send(
            chat,
            "⚠️ آیا مطمئنی تصویر پروفایل ربات حذف شود؟",
            inline([
                [{"text": "بله، حذف تصویر", "callback_data": "bot_identity_remove_photo_confirm", "style": "danger"}],
                [{"text": "انصراف", "callback_data": "bot_identity_info"}]
            ])
        )
        return

    if data == "bot_identity_remove_photo_confirm":
        try:
            api.remove_my_profile_photo()
            db.admin_log(user, "bot_profile_photo_remove", "تصویر پروفایل ربات از پنل مدیریت حذف شد")
            send(chat, "✅ درخواست حذف تصویر پروفایل اجرا شد.", bot_identity_menu())
        except Exception:
            log.exception("Bot profile photo removal failed")
            send(chat, "❌ حذف تصویر پروفایل ناموفق بود.", bot_identity_menu())
        return

    if data.startswith("admin_action:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        action = data.split(":", 1)[1]
        if action == "add_product":
            db.set_state(user, "admin_add_title", {})
            send(chat, "نام محصول جدید را وارد کنید:")
        elif action == "product_intake":
            begin_product_intake(user, chat)
        elif action == "products":
            show_admin_products(chat)
        elif action == "out_stock":
            show_admin_out_of_stock_variants(chat, 0)
        elif action == "missing_cost":
            show_admin_missing_cost_variants(chat, 0)
        elif action == "cost_import":
            set_admin_state(user, "admin_cost_price_import", {})
            send(chat, "دو ستون شناسه تنوع و قیمت خرید را از Excel کپی و اینجا ارسال کن. هر ردیف: شناسه<TAB>قیمت خرید (تومان). ردیف عنوان ستون را هم می‌توانی بفرستی.")
        elif action == "orders":
            admin_orders(chat)
        elif action == "sales_report":
            report = db.sales_report()
            send(chat, "📊 گزارش فروش\n\n"
                 f"تعداد سفارش‌ها: {report.get('orders_count', 0)}\n"
                 f"مجموع فروش: {money(report.get('sales_total', 0))}",
                 inline([[{"text": "🏠 پنل مدیریت", "callback_data": "admin_home"}]]))
        elif action == "customers":
            send(chat, f"تعداد مشتریان دارای سفارش: {db.customers_count()}",
                 inline([[{"text": "🏠 پنل مدیریت", "callback_data": "admin_home"}]]))
        elif action == "broadcast":
            start_broadcast(user, chat)
        elif action == "discounts":
            show_discount_admin(chat)
        elif action == "studio":
            show_campaign_studio_campaigns(chat)
        elif action == "discount_report":
            show_discount_report(chat)
        elif action == "payment":
            db.set_state(user, "admin_payment", {})
            send(chat, "اطلاعات پرداخت جدید را ارسال کنید:")
        elif action == "shipping":
            show_shipping_settings(chat)
        elif action == "profit":
            settings = db.get_discount_settings()
            set_admin_state(user, "admin_discount_profit_min_amount", {})
            send(chat, f"تنظیمات فعلی کف سود فروشگاه\nحداقل سود مبلغی: {money(settings['min_profit_amount'])}\n"
                 f"حداقل حاشیه سود: {settings['min_margin_bps'] / 100:.2f}٪\n\n"
                 "حداقل سود مبلغی جدید را به تومان وارد کن. ۰ یعنی بدون حداقل سود مبلغی.")
        elif action == "identity":
            send(chat, "🤖 تنظیمات هویت ربات گام استایل:", bot_identity_menu())
        elif action == "toggle_bot":
            enabled = not bot_is_enabled()
            set_bot_enabled(enabled)
            send(chat, "🟢 ربات با موفقیت فعال شد." if enabled else "🔴 ربات غیرفعال شد.",
                 admin_home())
        else:
            send(chat, "عملیات موردنظر شناخته نشد.", admin_home())
        return

    if data.startswith("admin_guide:"):
        page = safe_int(data.split(":", 1)[1], 0)
        show_admin_comprehensive_guide(chat, page)
        return

    if data == "admin_home":
        send(
            chat,
            "پنل مدیریت:",
            admin_home()
        )
        return

    if data.startswith("admin_out_stock:"):
        page = safe_int(data.split(":", 1)[1], 0)
        show_admin_out_of_stock_variants(chat, page)
        return

    if data.startswith("admin_missing_cost:"):
        page = safe_int(data.split(":", 1)[1], 0)
        show_admin_missing_cost_variants(chat, page)
        return

    if data == "admin_products":
        show_admin_products(chat)
        return

    if data.startswith("product_profit:"):
        if not admin_required(user):
            send(chat, "دسترسی مدیریت معتبر نیست.")
            return
        product_id=safe_int(data.split(":",1)[1])
        if not db.get_product(product_id):
            send(chat, "محصول پیدا نشد.")
            return
        set_admin_state(user, "admin_product_profit_min_amount", {"product_id": product_id})
        send(chat, "حداقل سود مبلغی اختصاصی این محصول را به تومان وارد کن. ۰ یعنی بدون حداقل سود مبلغی.")
        return

    if data.startswith("admin_product:"):
        try:
            show_admin_product(
                chat,
                int(data.split(":", 1)[1])
            )
        except Exception:
            send(chat, "شناسه محصول نامعتبر است.")

        return

    if data.startswith("publish_product:"):
        try:
            publish_product_to_channel(
                user,
                chat,
                int(data.split(":", 1)[1])
            )
        except Exception:
            send(chat, "شناسه محصول نامعتبر است.")

        return

    if data.startswith("edit_variants:"):
        try:
            show_admin_variants(
                chat,
                int(data.split(":", 1)[1])
            )
        except Exception:
            send(chat, "شناسه محصول نامعتبر است.")

        return

    # ----------------------------------------------
    # ویرایش مشخصات محصول
    # ----------------------------------------------

    if data.startswith("edit_product:"):
        try:
            product_id = int(
                data.split(":", 1)[1]
            )

            if not db.get_product(product_id):
                send(chat, "محصول پیدا نشد.")
                return

            set_admin_state(
                user,
                "admin_edit_product_title",
                {"product_id": product_id}
            )

            send(
                chat,
                "نام جدید محصول را وارد کنید:"
            )

        except Exception:
            send(chat, "شناسه محصول نامعتبر است.")

        return

    if data.startswith("edit_product_attrs:"):
        try:
            product_id = int(
                data.split(":", 1)[1]
            )

            product = db.get_product(
                product_id
            )

            if not product:
                send(chat, "محصول پیدا نشد.")
                return

            old_attrs = attrs_to_text(
                product.get("attributes")
                or product.get("attributes_json")
                or {}
            )

            set_admin_state(
                user,
                "admin_edit_product_attrs",
                {"product_id": product_id}
            )

            send(
                chat,
                "📋 ویژگی‌های محصول را ارسال کنید.\n\n"
                "فرمت:\n"
                "برند: نایک\n"
                "مدل: Air Max\n"
                "جنس: پنبه\n\n"
                "هر ویژگی در یک خط.\n"
                "برای پاک‌کردن همه ویژگی‌ها، - بفرستید.\n\n"
                "ویژگی‌های فعلی:\n"
                f"{old_attrs or 'ثبت نشده'}"
            )

        except Exception:
            send(chat, "شناسه محصول نامعتبر است.")

        return

    # ----------------------------------------------
    # تنوع
    # ----------------------------------------------

    if data.startswith("admin_variant:"):
        try:
            show_admin_variant(
                chat,
                int(data.split(":", 1)[1])
            )
        except Exception:
            send(chat, "شناسه تنوع نامعتبر است.")

        return

    if data.startswith("variant_attrs:"):
        try:
            variant_id = int(
                data.split(":", 1)[1]
            )

            variant = db.get_variant(
                variant_id
            )

            if not variant:
                send(chat, "تنوع پیدا نشد.")
                return

            old_attrs = attrs_to_text(
                variant.get("attributes")
                or variant.get("attributes_json")
                or {}
            )

            set_admin_state(
                user,
                "admin_variant_attrs",
                {"variant_id": variant_id}
            )

            send(
                chat,
                "🎨 ویژگی‌های تنوع را وارد کنید.\n\n"
                "مثال:\n"
                "سایز: XL\n"
                "رنگ: مشکی\n\n"
                "ویژگی‌های فعلی:\n"
                f"{old_attrs or 'ثبت نشده'}\n\n"
                "برای پاک‌کردن همه، - بفرستید."
            )

        except Exception:
            send(chat, "شناسه تنوع نامعتبر است.")

        return

    if data.startswith("add_variant:"):
        try:
            product_id = int(
                data.split(":", 1)[1]
            )

            product = db.get_product(
                product_id
            )

            if not product:
                send(chat, "محصول پیدا نشد.")
                return

            set_admin_state(
                user,
                "admin_new_variant_title",
                {"product_id": product_id}
            )

            send(
                chat,
                "نام تنوع جدید را وارد کنید.\n\n"
                "مثال: مشکی XL"
            )

        except Exception:
            send(chat, "شناسه محصول نامعتبر است.")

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
            "قیمت جدید را وارد کنید:"
        ),
        "variant_cost_price": (
            "cost_price",
            "admin_variant_cost_price",
            "قیمت خرید واقعی این تنوع را به تومان وارد کنید. برای حذف، 0 بفرستید:"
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
                variant_id = int(
                    data.split(":", 1)[1]
                )

                if not db.get_variant(
                    variant_id
                ):
                    send(chat, "تنوع پیدا نشد.")
                    return

                field, state_name, prompt = details

                set_admin_state(
                    user,
                    state_name,
                    {
                        "variant_id": variant_id,
                        "field": field
                    }
                )

                send(chat, prompt)

            except Exception:
                send(chat, "شناسه تنوع نامعتبر است.")

            return

    # ----------------------------------------------
    # فعال/غیرفعال
    # ----------------------------------------------

    if data.startswith("toggle_product:"):
        try:
            product_id = int(
                data.split(":", 1)[1]
            )

            send(
                chat,
                "از تغییر وضعیت محصول مطمئن هستید؟",
                inline([
                    [{"text":"✅ بله، تغییر بده","callback_data":f"confirm:toggle_product:{product_id}","style":"success"}],
                    [{"text":"↩️ انصراف","callback_data":f"admin_product:{product_id}"}]
                ])
            )

        except Exception:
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

                    send(
                        chat,
                        "✅ وضعیت محصول تغییر کرد."
                    )

                    show_admin_product(
                        chat,
                        item_id
                    )

                else:
                    send(
                        chat,
                        "تغییر وضعیت انجام نشد."
                    )

        except Exception:
            log.exception("Confirmation failed")
            send(chat, "اجرای عملیات ناموفق بود.")

        return

    # ----------------------------------------------
    # سفارش
    # ----------------------------------------------

    if data.startswith("approve:"):
        try:
            order_id = int(
                data.split(":", 1)[1]
            )

            order = db.get_order(
                order_id
            )

            if not order:
                send(chat, "سفارش پیدا نشد.")
                return

            success = approve_order_safely(
                order_id
            )

            if success:
                db.admin_log(
                    user,
                    "approve_order",
                    f"order_id={order_id}"
                )

                try:
                    send(
                        order["user_id"],
                        f"✅ پرداخت سفارش شماره "
                        f"{order_id} تأیید شد."
                    )
                except Exception:
                    pass

                send(
                    chat,
                    "✅ پرداخت تأیید شد."
                )

            else:
                send(
                    chat,
                    "این سفارش قابل تأیید نیست."
                )

        except Exception:
            log.exception("Approve order failed")
            send(chat, "تأیید سفارش انجام نشد.")

        return

    if data.startswith("reject:"):
        try:
            order_id = int(
                data.split(":", 1)[1]
            )

            order = db.get_order(
                order_id
            )

            if not order:
                send(chat, "سفارش پیدا نشد.")
                return

            success = reject_order_safely(
                order_id
            )

            if success:
                db.admin_log(
                    user,
                    "reject_order",
                    f"order_id={order_id}"
                )

                try:
                    send(
                        order["user_id"],
                        f"پرداخت سفارش شماره "
                        f"{order_id} رد شد."
                    )
                except Exception:
                    pass

                send(
                    chat,
                    "❌ سفارش رد شد."
                )

            else:
                send(
                    chat,
                    "این سفارش قابل رد کردن نیست."
                )

        except Exception:
            log.exception("Reject order failed")
            send(chat, "رد سفارش انجام نشد.")

        return

    # ----------------------------------------------
    # ارسال
    # ----------------------------------------------

    if data.startswith("shipping_edit:"):
        method = data.split(":", 1)[1]

        if method == "post":
            db.set_state(
                user,
                "admin_shipping_post",
                {}
            )

            send(
                chat,
                "📮 هزینه جدید پست را وارد کنید:"
            )

            return

        if method == "tipax":
            db.set_state(
                user,
                "admin_shipping_tipax",
                {}
            )

            send(
                chat,
                "📦 هزینه جدید تیپاکس را وارد کنید:"
            )

            return

    log.warning(
        "Unknown callback: %s",
        data
    )


# ==================================================
# Update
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

    callback = update.get(
        "callback_query"
    )

    if callback:
        process_callback(callback)

    with db.connect() as con:
        con.execute(
            """
            INSERT OR IGNORE INTO processed_updates(update_id)
            VALUES (?)
            """,
            (update_id,)
        )


# ==================================================
# اجرای ربات
# ==================================================


def run_campaign_scheduled_post_worker():
    channel_id = str(getattr(config, "CHANNEL_ID", "") or "").strip()
    if not channel_id:
        return
    try:
        posts = campaign_hub.claim_due_scheduled_posts(limit=5)
    except Exception:
        log.exception("Could not claim scheduled campaign posts")
        return
    for post in posts:
        try:
            if post.get("image_file_id"):
                api.send_photo(channel_id, post["image_file_id"], caption=post.get("text") or "")
            else:
                api.send(channel_id, post.get("text") or "")
            campaign_hub.finish_scheduled_post(post["id"], True)
        except Exception as exc:
            campaign_hub.finish_scheduled_post(post["id"], False, str(exc))
            log.exception("Scheduled campaign post failed: %s", post.get("id"))


def main():
    db.init_db()
    campaign_hub.ensure_schema()

    log.info(
        "Gam Style bot started"
    )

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

                        offset = (
                            update["update_id"] + 1
                        )

                    except Exception:
                        log.exception(
                            "Update processing failed: %s",
                            update.get("update_id")
                        )

                run_campaign_scheduled_post_worker()

            except KeyboardInterrupt:
                break

            except Exception:
                log.exception(
                    "Polling error"
                )

                time.sleep(3)

    finally:
        api.close()

        log.info(
            "Gam Style bot stopped"
        )


if __name__ == "__main__":
    main()