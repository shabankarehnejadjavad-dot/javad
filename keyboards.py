
def inline(rows):
    return {
        "inline_keyboard": rows
    }


def main_menu():
    return {
        "keyboard": [
            [
                {"text": "🛍 محصولات"},
                {"text": "🧺 سبد خرید"}
            ],
            [
                {"text": "📦 سفارش‌های من"},
                {"text": "👤 پروفایل"}
            ],
            [
                {"text": "🔎 جستجو"},
                {"text": "⭐ علاقه‌مندی‌ها"}
            ],
            [
                {"text": "🤝 پشتیبانی"},
                {"text": "🎁 قرعه‌کشی‌ها"}
            ],
            [
                {"text": "🔐 ورود مدیریت"}
            ]
        ],
        "resize_keyboard": True
    }


# =========================================================
# دسته‌بندی محصولات
# =========================================================

def product_categories():
    return inline([
        [
            {
                "text": "👕 پوشاک",
                "callback_data": "category:clothing"
            }
        ],
        [
            {
                "text": "👟 کفش",
                "callback_data": "category:shoes"
            }
        ],
        [
            {
                "text": "⌚ ساعت",
                "callback_data": "category:watch"
            }
        ],
        [
            {
                "text": "📦 سایر محصولات",
                "callback_data": "category:other"
            }
        ],
        [
            {
                "text": "🔙 بازگشت",
                "callback_data": "menu"
            }
        ]
    ])


def admin_product_categories():
    return inline([
        [
            {
                "text": "👕 پوشاک",
                "callback_data": "admin_category:clothing"
            }
        ],
        [
            {
                "text": "👟 کفش",
                "callback_data": "admin_category:shoes"
            }
        ],
        [
            {
                "text": "⌚ ساعت",
                "callback_data": "admin_category:watch"
            }
        ],
        [
            {
                "text": "📦 سایر محصولات",
                "callback_data": "admin_category:other"
            }
        ],
        [
            {
                "text": "❌ انصراف",
                "callback_data": "admin_products",
                "style": "danger"
            }
        ]
    ])


# =========================================================
# ویژگی‌های محصول
# =========================================================

def attribute_value_menu(
    attribute_key,
    product_id=None
):
    suffix = (
        f":{product_id}"
        if product_id is not None
        else ""
    )

    return inline([
        [
            {
                "text": "✏️ وارد کردن مقدار",
                "callback_data":
                    f"attribute_value:{attribute_key}{suffix}"
            }
        ],
        [
            {
                "text": "⏭ رد کردن",
                "callback_data":
                    f"attribute_skip:{attribute_key}{suffix}"
            }
        ],
        [
            {
                "text": "❌ لغو",
                "callback_data": "cancel",
                "style": "danger"
            }
        ]
    ])


# =========================================================
# تنوع‌ها
# =========================================================

def variants(options):
    rows = []

    for item in options:

        title = str(
            item.get("title", "")
        )

        price = int(
            item.get("price", 0)
        )

        stock = int(
            item.get("stock", 0)
        )

        rows.append([
            {
                "text": (
                    f"{title} | "
                    f"{price:,} تومان | "
                    f"موجودی {stock}"
                ),
                "callback_data": f"variant:{item['id']}"
            }
        ])

    rows.append([
        {
            "text": "🔙 بازگشت به محصولات",
            "callback_data": "menu"
        }
    ])

    return inline(rows)


def quantities(variant_id):

    rows = []

    for start in (1, 4, 7):

        rows.append([
            {
                "text": str(number),
                "callback_data":
                    f"qty:{variant_id}:{number}"
            }

            for number
            in range(
                start,
                start + 3
            )
        ])

    rows.append([
        {
            "text": "🔙 بازگشت",
            "callback_data":
                f"variant:{variant_id}"
        }
    ])

    return inline(rows)


# =========================================================
# سبد خرید
# =========================================================

def cart_menu():

    return inline([
        [
            {
                "text": "🏷 ثبت کد تخفیف",
                "callback_data": "discount_code"
            },
            {
                "text": "🗑 حذف کد",
                "callback_data": "discount_remove"
            }
        ],
        [
            {
                "text": "✅ تکمیل خرید",
                "callback_data": "checkout",
                "style": "success"
            }
        ],
        [
            {
                "text": "🗑 خالی کردن سبد",
                "callback_data": "cart_clear",
                "style": "danger"
            }
        ],
        [
            {
                "text": "🛍 ادامه خرید",
                "callback_data": "menu"
            }
        ]
    ])


# =========================================================
# ارسال
# =========================================================

def shipping_menu():

    return inline([
        [
            {
                "text": "📮 پست",
                "callback_data": "shipping:post"
            }
        ],
        [
            {
                "text": "🚚 تیپاکس",
                "callback_data": "shipping:tipax"
            }
        ],
        [
            {
                "text": "❌ لغو",
                "callback_data": "cancel",
                "style": "danger"
            }
        ]
    ])


# =========================================================
# لیست محصولات
# =========================================================

def product_list(products):

    rows = []

    for product in products:

        category = product.get(
            "category_name",
            ""
        )

        title = product.get(
            "title",
            "محصول"
        )

        text = (
            f"{title}"
            f"{' | ' + category if category else ''}"
        )

        rows.append([
            {
                "text": text,
                "callback_data": f"product:{product['id']}"
            }
        ])

    rows.append([
        {
            "text": "🔙 بازگشت",
            "callback_data": "menu"
        }
    ])

    return inline(rows)


# =========================================================
# مدیریت
# =========================================================

def admin_home():

    return {
        "keyboard": [
            [
                {"text": "➕ افزودن محصول"},
                {"text": "📦 مدیریت محصولات"}
            ],
            [
                {"text": "🧾 سفارش‌ها"},
                {"text": "📊 گزارش فروش"}
            ],
            [
                {"text": "💳 تنظیمات پرداخت"},
                {"text": "👥 مشتریان"}
            ],
            [
                {"text": "🚪 خروج از مدیریت"}
            ]
        ],
        "resize_keyboard": True
    }


def admin_order_menu(order_id):

    return inline([
        [
            {
                "text": "✅ تأیید پرداخت",
                "callback_data":
                    f"approve:{order_id}",
                "style": "success"
            },
            {
                "text": "❌ رد پرداخت",
                "callback_data":
                    f"reject:{order_id}",
                "style": "danger"
            }
        ]
    ])


def admin_product_menu(
    product_id,
    active=True
):

    status_text = (
        "غیرفعال کردن"
        if active
        else
        "فعال کردن"
    )

    return inline([
        [
            {
                "text": "✏️ ویرایش مشخصات",
                "callback_data":
                    f"edit_product:{product_id}"
            }
        ],
        [
            {
                "text": "🏷 مدیریت ویژگی‌ها",
                "callback_data":
                    f"edit_attributes:{product_id}"
            }
        ],
        [
            {
                "text": "💰 مدیریت قیمت و موجودی",
                "callback_data":
                    f"edit_variants:{product_id}"
            }
        ],
        [
            {
                "text": status_text,
                "callback_data":
                    f"toggle_product:{product_id}"
            }
        ],
        [
            {
                "text": "🔙 بازگشت به محصولات",
                "callback_data":
                    "admin_products"
            }
        ]
    ])


def admin_variant_menu(variant_id):

    return inline([
        [
            {
                "text": "✏️ تغییر نام تنوع",
                "callback_data":
                    f"variant_title:{variant_id}"
            }
        ],
        [
            {
                "text": "🏷 تغییر ویژگی‌های تنوع",
                "callback_data":
                    f"variant_attributes:{variant_id}"
            }
        ],
        [
            {
                "text": "💰 تغییر قیمت",
                "callback_data":
                    f"variant_price:{variant_id}"
            }
        ],
        [
            {
                "text": "📦 تغییر موجودی",
                "callback_data":
                    f"variant_stock:{variant_id}"
            }
        ],
        [
            {
                "text": "🔙 بازگشت",
                "callback_data":
                    "admin_products"
            }
        ]
    ])


def admin_confirm(
    action,
    item_id
):

    return inline([
        [
            {
                "text": "✅ بله، تأیید",
                "callback_data":
                    f"confirm:{action}:{item_id}",
                "style": "success"
            },
            {
                "text": "❌ انصراف",
                "callback_data":
                    "admin_products",
                "style": "danger"
            }
        ]
    ])
