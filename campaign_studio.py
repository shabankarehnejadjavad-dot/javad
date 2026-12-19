"""Campaign studio diagnostics. Images are supplied by the store administrator."""


def format_empty_campaign_diagnostics(result: dict) -> str:
    """Explain why no campaign products are eligible for campaign content."""
    result = result or {}
    diagnostics = result.get("diagnostics") or {}
    lines = [
        "برای این کمپین هنوز محصول واجد شرایط پیدا نشد.",
        "",
        "نتیجه بررسی:"
    ]
    labels = (
        ("unknown_cost", "تنوع‌های دارای سود نامشخص (قیمت خرید ثبت نشده)"),
        ("profit_floor", "تنوع‌هایی که تخفیف از کف سود مجازشان عبور می‌کند"),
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
    if int(diagnostics.get("unknown_cost") or 0):
        lines.extend(("", "تخفیف بر اساس قیمت فروش محاسبه می‌شود؛ برای تنوع‌های بدون قیمت خرید، سود قابل تضمین نیست."))
    if int(diagnostics.get("profit_floor") or 0):
        lines.extend(("", "قیمت خرید و تنظیمات کف سود فروشگاه و محصول را بررسی کن؛ کف سود را صرفاً برای انتشار محتوا کاهش نده."))
    return "\n".join(lines)



def asset_status_label(asset):
    """Return a short, consistent status label for campaign studio product lists."""
    if not asset:
        return "بدون تصویر"
    status = str(asset.get("status") or "")
    if status == "published":
        return "منتشرشده"
    if status == "ready" and str(asset.get("image_file_id") or "").strip():
        return "آماده انتشار"
    return "بدون تصویر"
