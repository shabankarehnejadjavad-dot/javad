"""Offline campaign poster composition for Gam Style."""
from __future__ import annotations

import io
import re


def _rtl(value):
    text = str(value or "")
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text


def _font(ImageFont, size):
    candidates = (
        "/system/fonts/NotoNaskhArabic-Regular.ttf",
        "/system/fonts/NotoSansArabic-Regular.ttf",
        "/system/fonts/DroidNaskh-Regular.ttf",
        "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def _money(value):
    value = max(0, int(value or 0))
    return f"{value:,}".translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")) + " تومان"


def _palette(campaign_title, style="auto"):
    title = str(campaign_title or "").lower()
    if style == "luxury":
        return ("#111827", "#263449", "#D6B56D", "#F8F3E8", "#FFFFFF")
    if style == "minimal":
        return ("#F3F4F6", "#E5E7EB", "#111827", "#111827", "#374151")
    if style == "festive":
        return ("#7F1D1D", "#BE123C", "#FDE68A", "#FFF7ED", "#FFFFFF")
    if any(word in title for word in ("یلدا", "چله")):
        return ("#24133D", "#641D45", "#F4C96B", "#FFF7E8", "#FFFFFF")
    if any(word in title for word in ("نوروز", "بهار")):
        return ("#123B32", "#26745B", "#E8C66A", "#F6F7E9", "#FFFFFF")
    if any(word in title for word in ("بلک", "black", "حراج")):
        return ("#151515", "#343434", "#F59E0B", "#FFF7ED", "#FFFFFF")
    return ("#14263D", "#24516A", "#E9C46A", "#F7F4EC", "#FFFFFF")


def render_campaign_poster(
    source_image: bytes,
    campaign_title: str,
    product_title: str,
    old_price: int,
    new_price: int,
    discount_amount: int,
    discount_percent: int = 0,
    code: str = "",
    style: str = "auto",
    headline: str = "",
) -> bytes:
    """Create a square campaign poster in memory; no files or network required."""
    try:
        from PIL import Image, ImageDraw, ImageFont, ImageOps
    except ImportError as exc:
        raise RuntimeError(
            "برای ساخت پوستر، بسته تصویری Pillow نصب نیست؛ دستور نصب آن در راهنمای به‌روزرسانی آمده است."
        ) from exc

    if not source_image:
        raise ValueError("تصویر محصول خالی است.")

    base, accent, gold, ink, white = _palette(campaign_title, style)
    width = height = 1080
    canvas = Image.new("RGB", (width, height), base)
    draw = ImageDraw.Draw(canvas)

    # Smooth vertical background gradient.
    c1 = tuple(int(base[i:i + 2], 16) for i in (1, 3, 5))
    c2 = tuple(int(accent[i:i + 2], 16) for i in (1, 3, 5))
    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3))
        draw.line((0, y, width, y), fill=color)

    # Decorative shapes and product stage.
    draw.ellipse((760, -250, 1320, 310), fill=accent)
    draw.ellipse((-260, 760, 260, 1280), fill=accent)
    draw.rounded_rectangle((54, 60, 1026, 1020), radius=42, fill="#FFFFFF")
    draw.rounded_rectangle((74, 80, 1006, 1000), radius=34, fill="#F8F7F3")

    # Product image is contained, never cropped.
    try:
        product = Image.open(io.BytesIO(source_image)).convert("RGBA")
        product.thumbnail((510, 610), Image.Resampling.LANCZOS)
        stage = Image.new("RGBA", (550, 650), (255, 255, 255, 0))
        px = (550 - product.width) // 2
        py = (650 - product.height) // 2
        stage.alpha_composite(product, (px, py))
        canvas_rgba = canvas.convert("RGBA")
        canvas_rgba.alpha_composite(stage, (80, 245))
        canvas = canvas_rgba.convert("RGB")
        draw = ImageDraw.Draw(canvas)
    except Exception as exc:
        raise ValueError("تصویر محصول قابل پردازش نیست.") from exc

    title_font = _font(ImageFont, 46)
    campaign_font = _font(ImageFont, 34)
    product_font = _font(ImageFont, 39)
    price_font = _font(ImageFont, 42)
    small_font = _font(ImageFont, 27)
    badge_font = _font(ImageFont, 38)

    draw.rounded_rectangle((665, 118, 950, 184), radius=26, fill=gold)
    badge_text = (f"{int(discount_percent)}٪ تخفیف" if discount_percent > 0 else "قیمت ویژه")
    draw.text((808, 151), _rtl(badge_text), font=badge_font, fill="#172033", anchor="mm")

    campaign = str(campaign_title or "جشنواره گام استایل").strip()[:32]
    draw.text((950, 225), _rtl(campaign), font=campaign_font, fill=base, anchor="ra")
    top_line = str(headline or "فرصت خرید ویژه").strip()[:34]
    draw.text((950, 285), _rtl(top_line), font=title_font, fill=base, anchor="ra")

    product_name = str(product_title or "محصول گام استایل").strip()
    if len(product_name) > 27:
        product_name = product_name[:26] + "…"
    draw.text((950, 390), _rtl(product_name), font=product_font, fill="#202938", anchor="ra")

    draw.text((950, 505), _rtl("قیمت قبلی"), font=small_font, fill="#6B7280", anchor="ra")
    old_text = _money(old_price)
    old_box = draw.textbbox((950, 560), _rtl(old_text), font=price_font, anchor="ra")
    draw.text((950, 560), _rtl(old_text), font=price_font, fill="#7B8491", anchor="ra")
    draw.line((old_box[0] - 5, (old_box[1] + old_box[3]) // 2, old_box[2] + 8,
               (old_box[1] + old_box[3]) // 2), fill="#C24141", width=5)

    draw.text((950, 650), _rtl("قیمت جشنواره"), font=small_font, fill="#6B7280", anchor="ra")
    draw.text((950, 720), _rtl(_money(new_price)), font=title_font, fill="#16704D", anchor="ra")

    saving = _money(discount_amount)
    draw.rounded_rectangle((660, 785, 950, 850), radius=20, fill="#E8F3EC")
    draw.text((805, 817), _rtl("صرفه‌جویی " + saving), font=small_font, fill="#14532D", anchor="mm")

    if code:
        code_text = "کد تخفیف: " + str(code)[:32]
        draw.text((950, 900), _rtl(code_text), font=small_font, fill="#7C2D12", anchor="ra")

    draw.line((115, 925, 965, 925), fill="#D9DDE2", width=2)
    draw.text((950, 960), _rtl("گام استایل | خرید مطمئن و آسان"), font=small_font, fill="#45515F", anchor="ra")

    output = io.BytesIO()
    canvas.save(output, format="JPEG", quality=91, optimize=True)
    return output.getvalue()



def format_empty_campaign_diagnostics(result: dict) -> str:
    """Explain why no campaign products are eligible for poster generation."""
    result = result or {}
    diagnostics = result.get("diagnostics") or {}
    lines = [
        "برای این کمپین هنوز محصول واجد شرایط ساخت پوستر پیدا نشد.",
        "",
        "نتیجه بررسی:"
    ]
    labels = (
        ("no_matching_rule", "تنوع‌هایی که قانون مستقیم این کمپین شاملشان نمی‌شود"),
        ("missing_cost", "تنوع‌های بدون قیمت خرید ثبت‌شده"),
        ("profit_floor", "تنوع‌هایی که تخفیف از کف سود مجازشان عبور می‌کند"),
        ("missing_images", "تنوع‌های بدون تصویر قابل استفاده"),
        ("no_stock", "تنوع‌های بدون موجودی"),
    )
    has_detail = False
    for key, label in labels:
        count = int(diagnostics.get(key) or 0)
        if count:
            lines.append(f"• {label}: {count}")
            has_detail = True
    if result.get("non_product_rules"):
        lines.append("• این کمپین قانون سبد خرید یا ارسال هم دارد؛ این قوانین به‌تنهایی قیمت یک محصول را کاهش نمی‌دهند.")
        has_detail = True
    if not has_detail:
        lines.append("• قانون مستقیم فعال با محصول یا تنوع موجود تطبیق پیدا نکرده است، یا شرط دیگری مانع اعمال تخفیف شده است.")
    if int(diagnostics.get("missing_cost") or 0):
        lines.extend((
            "",
            "برای حفظ سود، قیمت خرید نامشخص را صفر فرض نمی‌کنیم. قیمت خرید تنوع‌های مربوط را در مدیریت محصولات ثبت کن."
        ))
    if int(diagnostics.get("profit_floor") or 0):
        lines.extend((
            "",
            "برای مواردی که کف سود مانع شده، قیمت خرید و تنظیمات کف سود فروشگاه و محصول را بررسی کن؛ کف سود را صرفاً برای ساخت پوستر کاهش نده."
        ))
    return "\\n".join(lines)
