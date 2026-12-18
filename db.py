import json
import sqlite3
import re
import discount_engine
import time
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone


DB = Path(__file__).parent / "data" / "store.db"


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(
        str(DB),
        timeout=20
    )

    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 20000")

    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def columns(con, table):
    return {
        row["name"]
        for row in con.execute(
            "PRAGMA table_info({})".format(table)
        ).fetchall()
    }


def add_column(con, table, column, definition):
    if column not in columns(con, table):
        con.execute(
            "ALTER TABLE {} ADD COLUMN {} {}".format(
                table,
                column,
                definition
            )
        )


def insert_dynamic(con, table, values):
    available = columns(con, table)

    data = {
        key: value
        for key, value in values.items()
        if key in available
    }

    if not data:
        raise ValueError(
            "No valid columns for table: " + table
        )

    names = list(data.keys())
    placeholders = ",".join("?" for _ in names)

    sql = (
        "INSERT INTO {} ({}) VALUES ({})"
        .format(
            table,
            ",".join(names),
            placeholders
        )
    )

    cursor = con.execute(
        sql,
        [data[name] for name in names]
    )

    return cursor.lastrowid


def update_dynamic(con, table, row_id, values):
    available = columns(con, table)

    data = {
        key: value
        for key, value in values.items()
        if key in available
    }

    if not data:
        return False

    assignments = ", ".join(
        "{} = ?".format(key)
        for key in data
    )

    cursor = con.execute(
        "UPDATE {} SET {} WHERE id = ?".format(
            table,
            assignments
        ),
        list(data.values()) + [int(row_id)]
    )

    return cursor.rowcount > 0


def security_session_column(con):
    available = columns(con, "admin_security")

    if "session_expires" in available:
        return "session_expires"

    if "session_until" in available:
        return "session_until"

    add_column(
        con,
        "admin_security",
        "session_expires",
        "INTEGER DEFAULT 0"
    )

    return "session_expires"


# =========================================================
# JSON helpers
# =========================================================

def json_dumps(value):
    return json.dumps(
        value if isinstance(value, dict) else {},
        ensure_ascii=False,
        separators=(",", ":")
    )


def json_loads(value):
    if not value:
        return {}

    try:
        result = json.loads(value)

        if isinstance(result, dict):
            return result

    except (TypeError, ValueError, json.JSONDecodeError):
        pass

    return {}


def normalize_attributes(attributes):
    if attributes is None:
        return {}

    if isinstance(attributes, str):
        return json_loads(attributes)

    if isinstance(attributes, dict):
        result = {}

        for key, value in attributes.items():
            key = str(key).strip()

            if not key:
                continue

            if value is None:
                continue

            value = str(value).strip()

            if value:
                result[key] = value

        return result

    return {}


# =========================================================
# دیتابیس
# =========================================================

def init_db():
    with connect() as con:

        con.executescript("""
        CREATE TABLE IF NOT EXISTS customers (
            user_id INTEGER PRIMARY KEY,
            first_name TEXT DEFAULT '',
            last_name TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            national_id TEXT DEFAULT '',
            birth_date TEXT DEFAULT '',
            telephone TEXT DEFAULT '',
            created_at TEXT DEFAULT '',
            updated_at TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            image_file_id TEXT DEFAULT '',
            category TEXT DEFAULT 'other',
            attributes TEXT DEFAULT '{}',
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT '',
            updated_at TEXT DEFAULT '',
            original_caption TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS product_images (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            file_id TEXT NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT ''
        );

        CREATE INDEX IF NOT EXISTS idx_product_images_product
            ON product_images(product_id, position, id);

        CREATE TABLE IF NOT EXISTS variants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            price INTEGER NOT NULL DEFAULT 0,
            stock INTEGER DEFAULT 0,
            attributes TEXT DEFAULT '{}',
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS variant_bundle_components (
            bundle_variant_id INTEGER NOT NULL,
            component_variant_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 1 CHECK(quantity > 0),
            PRIMARY KEY (bundle_variant_id, component_variant_id),
            FOREIGN KEY (bundle_variant_id) REFERENCES variants(id) ON DELETE CASCADE,
            FOREIGN KEY (component_variant_id) REFERENCES variants(id) ON DELETE RESTRICT
        );

        CREATE TABLE IF NOT EXISTS carts (
            user_id INTEGER NOT NULL,
            variant_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            updated_at TEXT DEFAULT '',
            PRIMARY KEY (user_id, variant_id)
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            total INTEGER DEFAULT 0,
            shipping_cost INTEGER DEFAULT 0,
            final_total INTEGER DEFAULT 0,
            status TEXT DEFAULT 'pending',
            payment_status TEXT DEFAULT 'unpaid',
            shipping_method TEXT DEFAULT '',
            recipient_name TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            address TEXT DEFAULT '',
            postal_code TEXT DEFAULT '',
            tracking_code TEXT DEFAULT '',
            admin_note TEXT DEFAULT '',
            created_at TEXT DEFAULT '',
            updated_at TEXT DEFAULT '',
            receiver_name TEXT DEFAULT '',
            receipt_file_id TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER,
            variant_id INTEGER,
            product_title TEXT NOT NULL,
            variant_title TEXT NOT NULL,
            unit_price INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            line_total INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS user_state (
            user_id INTEGER PRIMARY KEY,
            state TEXT NOT NULL,
            payload TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS processed_updates (
            update_id INTEGER PRIMARY KEY
        );

        CREATE TABLE IF NOT EXISTS admin_security (
            user_id INTEGER PRIMARY KEY,
            failed_attempts INTEGER DEFAULT 0,
            locked_until INTEGER DEFAULT 0,
            session_expires INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS admin_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            details TEXT DEFAULT '',
            created_at TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS payment_receipts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            file_id TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            admin_note TEXT DEFAULT '',
            created_at TEXT DEFAULT '',
            reviewed_at TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS addresses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            recipient_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            address TEXT NOT NULL,
            postal_code TEXT NOT NULL,
            created_at TEXT DEFAULT '',
            is_default INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS favorites (
            user_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            created_at TEXT DEFAULT '',
            PRIMARY KEY (user_id, product_id)
        );

        CREATE TABLE IF NOT EXISTS wallet_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            transaction_type TEXT NOT NULL,
            description TEXT DEFAULT '',
            created_at TEXT DEFAULT ''
        );
        """)


        CREATE TABLE IF NOT EXISTS discount_campaigns (
          id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'draft', starts_at TEXT DEFAULT '', ends_at TEXT DEFAULT '',
          priority INTEGER NOT NULL DEFAULT 0, allow_stacking INTEGER NOT NULL DEFAULT 0,
          created_at TEXT DEFAULT '', updated_at TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS discount_rules (
          id INTEGER PRIMARY KEY AUTOINCREMENT, campaign_id INTEGER NOT NULL,
          title TEXT NOT NULL, discount_type TEXT NOT NULL CHECK(discount_type IN ('percent','fixed')),
          discount_value INTEGER NOT NULL CHECK(discount_value > 0),
          scope TEXT NOT NULL DEFAULT 'cart' CHECK(scope IN ('product','variant','category','cart','shipping')),
          min_order_amount INTEGER NOT NULL DEFAULT 0, min_quantity INTEGER NOT NULL DEFAULT 0,
          max_discount INTEGER NOT NULL DEFAULT 0, requires_code INTEGER NOT NULL DEFAULT 0,
          new_customer_only INTEGER NOT NULL DEFAULT 0, priority INTEGER NOT NULL DEFAULT 0,
          allow_stacking INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active',
          FOREIGN KEY(campaign_id) REFERENCES discount_campaigns(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS discount_rule_targets (
          rule_id INTEGER NOT NULL, target_type TEXT NOT NULL, target_id TEXT NOT NULL,
          PRIMARY KEY(rule_id,target_type,target_id),
          FOREIGN KEY(rule_id) REFERENCES discount_rules(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS discount_codes (
          id INTEGER PRIMARY KEY AUTOINCREMENT, campaign_id INTEGER NOT NULL, rule_id INTEGER NOT NULL,
          code TEXT NOT NULL UNIQUE, normalized_code TEXT NOT NULL UNIQUE,
          max_uses INTEGER NOT NULL DEFAULT 0, max_uses_per_customer INTEGER NOT NULL DEFAULT 0,
          used_count INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active',
          starts_at TEXT DEFAULT '', ends_at TEXT DEFAULT '',
          FOREIGN KEY(campaign_id) REFERENCES discount_campaigns(id) ON DELETE CASCADE,
          FOREIGN KEY(rule_id) REFERENCES discount_rules(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS cart_discount_codes (
          user_id INTEGER PRIMARY KEY, code TEXT NOT NULL, updated_at TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS discount_redemptions (
          id INTEGER PRIMARY KEY AUTOINCREMENT, code_id INTEGER NOT NULL, rule_id INTEGER NOT NULL,
          campaign_id INTEGER NOT NULL, order_id INTEGER NOT NULL UNIQUE, user_id INTEGER NOT NULL,
          status TEXT NOT NULL DEFAULT 'reserved' CHECK(status IN ('reserved','consumed','released')),
          created_at TEXT DEFAULT '', updated_at TEXT DEFAULT '',
          FOREIGN KEY(code_id) REFERENCES discount_codes(id), FOREIGN KEY(order_id) REFERENCES orders(id)
        );
        CREATE INDEX IF NOT EXISTS idx_discount_redemptions_code_status
          ON discount_redemptions(code_id,status);
        CREATE TABLE IF NOT EXISTS order_discounts (
          id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
          campaign_id INTEGER, rule_id INTEGER, code_id INTEGER, title TEXT NOT NULL,
          kind TEXT NOT NULL, amount INTEGER NOT NULL, snapshot_json TEXT NOT NULL DEFAULT '{}',
          created_at TEXT DEFAULT '', FOREIGN KEY(order_id) REFERENCES orders(id)
        );
        CREATE TABLE IF NOT EXISTS discount_settings (
          key TEXT PRIMARY KEY, value INTEGER NOT NULL DEFAULT 0
        );

        migrations = {
            "customers": {
                "first_name": "TEXT DEFAULT ''",
                "last_name": "TEXT DEFAULT ''",
                "phone": "TEXT DEFAULT ''",
                "national_id": "TEXT DEFAULT ''",
                "birth_date": "TEXT DEFAULT ''",
                "telephone": "TEXT DEFAULT ''",
                "created_at": "TEXT DEFAULT ''",
                "updated_at": "TEXT DEFAULT ''",
            },

            "products": {
                "description": "TEXT DEFAULT ''",
                "image_file_id": "TEXT DEFAULT ''",
                "original_caption": "TEXT DEFAULT ''",

                # جدید
                "category": "TEXT DEFAULT 'other'",
                "attributes": "TEXT DEFAULT '{}'",

                "active": "INTEGER DEFAULT 1",
                "created_at": "TEXT DEFAULT ''",
                "updated_at": "TEXT DEFAULT ''",
            },

            "variants": {
                "price": "INTEGER NOT NULL DEFAULT 0",
                "cost_price": "INTEGER",
                "stock": "INTEGER DEFAULT 0",

                # جدید
                "attributes": "TEXT DEFAULT '{}'",

                "active": "INTEGER DEFAULT 1",
                "created_at": "TEXT DEFAULT ''",
            },

            "carts": {
                "updated_at": "TEXT DEFAULT ''",
            },

            "orders": {
                "total": "INTEGER DEFAULT 0",
                "shipping_cost": "INTEGER DEFAULT 0",
                "final_total": "INTEGER DEFAULT 0",
                "discount_total": "INTEGER NOT NULL DEFAULT 0",
                "item_discount": "INTEGER NOT NULL DEFAULT 0",
                "cart_discount": "INTEGER NOT NULL DEFAULT 0",
                "shipping_discount": "INTEGER NOT NULL DEFAULT 0",
                "discount_code": "TEXT",
                "status": "TEXT DEFAULT 'pending'",
                "payment_status": "TEXT DEFAULT 'unpaid'",
                "shipping_method": "TEXT DEFAULT ''",
                "recipient_name": "TEXT DEFAULT ''",
                "phone": "TEXT DEFAULT ''",
                "address": "TEXT DEFAULT ''",
                "postal_code": "TEXT DEFAULT ''",
                "tracking_code": "TEXT DEFAULT ''",
                "admin_note": "TEXT DEFAULT ''",
                "created_at": "TEXT DEFAULT ''",
                "updated_at": "TEXT DEFAULT ''",
                "receiver_name": "TEXT DEFAULT ''",
                "receipt_file_id": "TEXT DEFAULT ''",
            },

            "order_items": {
                "product_id": "INTEGER",
                "variant_id": "INTEGER",
                "product_title": "TEXT DEFAULT ''",
                "variant_title": "TEXT DEFAULT ''",
                "unit_price": "INTEGER NOT NULL DEFAULT 0",
                "quantity": "INTEGER NOT NULL DEFAULT 1",
                "line_total": "INTEGER NOT NULL DEFAULT 0",
                "original_unit_price": "INTEGER NOT NULL DEFAULT 0",
                "item_discount": "INTEGER NOT NULL DEFAULT 0",
                "cost_price_snapshot": "INTEGER",
            },

            "user_state": {
                "state": "TEXT DEFAULT ''",
                "payload": "TEXT DEFAULT ''",
            },

            "admin_security": {
                "failed_attempts": "INTEGER DEFAULT 0",
                "locked_until": "INTEGER DEFAULT 0",
            },

            "admin_logs": {
                "admin_id": "INTEGER",
                "action": "TEXT DEFAULT ''",
                "details": "TEXT DEFAULT ''",
                "created_at": "TEXT DEFAULT ''",
            },

            "payment_receipts": {
                "user_id": "INTEGER",
                "file_id": "TEXT DEFAULT ''",
                "status": "TEXT DEFAULT 'pending'",
                "admin_note": "TEXT DEFAULT ''",
                "created_at": "TEXT DEFAULT ''",
                "reviewed_at": "TEXT DEFAULT ''",
            },
        }

        for table, fields in migrations.items():
            for name, definition in fields.items():
                add_column(
                    con,
                    table,
                    name,
                    definition
                )

        security_session_column(con)

        # محصولات قدیمی
        con.execute("""
            UPDATE products
            SET category = 'other'
            WHERE category IS NULL
               OR category = ''
        """)

        con.execute("""
            UPDATE products
            SET attributes = '{}'
            WHERE attributes IS NULL
               OR attributes = ''
        """)

        con.execute("""
            UPDATE variants
            SET attributes = '{}'
            WHERE attributes IS NULL
               OR attributes = ''
        """)

        con.execute("""
            UPDATE orders
            SET payment_status = 'unpaid'
            WHERE payment_status IS NULL
               OR payment_status = ''
        """)

        con.execute("""
            UPDATE orders
            SET created_at = ?
            WHERE created_at IS NULL
               OR created_at = ''
        """, (now(),))


# =========================================================
# مشخصات پیش‌فرض دسته‌ها
# =========================================================

PRODUCT_CATEGORY_FIELDS = {
    "clothing": [
        ("سایز", "size"),
        ("رنگ", "color"),
        ("جنس", "material"),
        ("برند", "brand"),
        ("مدل", "model"),
        ("طرح", "pattern"),
        ("فصل", "season"),
        ("مناسب برای", "gender"),
    ],

    "shoes": [
        ("سایز", "size"),
        ("رنگ", "color"),
        ("جنس رویه", "upper_material"),
        ("جنس زیره", "sole_material"),
        ("برند", "brand"),
        ("مدل", "model"),
        ("نوع کفش", "shoe_type"),
        ("مناسب برای", "gender"),
    ],

    "watch": [
        ("برند", "brand"),
        ("مدل", "model"),
        ("رنگ", "color"),
        ("جنس بند", "strap_material"),
        ("جنس قاب", "case_material"),
        ("نوع موتور", "movement"),
        ("نوع نمایش", "display"),
        ("ضدآب", "water_resistance"),
        ("قطر صفحه", "dial_diameter"),
        ("مناسب برای", "gender"),
    ],

    "other": []
}


CATEGORY_NAMES = {
    "clothing": "پوشاک",
    "shoes": "کفش",
    "watch": "ساعت",
    "other": "سایر",
}


def get_category_fields(category):
    return PRODUCT_CATEGORY_FIELDS.get(
        str(category).strip(),
        []
    )


def get_category_name(category):
    return CATEGORY_NAMES.get(
        str(category).strip(),
        "سایر"
    )


# =========================================================
# محصولات
# =========================================================

def add_product(
    title,
    variant_title,
    price,
    stock,
    description="",
    category="other",
    attributes=None,
    variant_attributes=None
):
    title = str(title).strip()
    variant_title = str(variant_title).strip()

    price = int(price)
    stock = int(stock)

    category = str(category or "other").strip()

    attributes = normalize_attributes(attributes)
    variant_attributes = normalize_attributes(
        variant_attributes
    )

    if not title or not variant_title:
        raise ValueError(
            "عنوان محصول و تنوع الزامی است."
        )

    if price < 0 or stock < 0:
        raise ValueError(
            "قیمت و موجودی نمی‌توانند منفی باشند."
        )

    timestamp = now()

    with connect() as con:

        product = con.execute("""
            SELECT id
            FROM products
            WHERE title = ?
            ORDER BY id
            LIMIT 1
        """, (title,)).fetchone()

        if product:

            product_id = int(product["id"])

            con.execute("""
                UPDATE products
                SET description = ?,
                    category = ?,
                    attributes = ?,
                    active = 1,
                    updated_at = ?
                WHERE id = ?
            """, (
                description,
                category,
                json_dumps(attributes),
                timestamp,
                product_id
            ))

        else:

            product_id = insert_dynamic(
                con,
                "products",
                {
                    "title": title,
                    "description": description,
                    "category": category,
                    "attributes": json_dumps(
                        attributes
                    ),
                    "active": 1,
                    "created_at": timestamp,
                    "updated_at": timestamp,
                }
            )

        variant = con.execute("""
            SELECT id
            FROM variants
            WHERE product_id = ?
              AND title = ?
            ORDER BY id
            LIMIT 1
        """, (
            product_id,
            variant_title
        )).fetchone()

        if variant:

            con.execute("""
                UPDATE variants
                SET price = ?,
                    stock = ?,
                    attributes = ?,
                    active = 1
                WHERE id = ?
            """, (
                price,
                stock,
                json_dumps(variant_attributes),
                variant["id"]
            ))

        else:

            insert_dynamic(
                con,
                "variants",
                {
                    "product_id": product_id,
                    "title": variant_title,
                    "price": price,
                    "stock": stock,
                    "attributes": json_dumps(
                        variant_attributes
                    ),
                    "active": 1,
                    "created_at": timestamp,
                }
            )

        return product_id


def list_products(active_only=True):
    with connect() as con:

        sql = "SELECT * FROM products"

        if active_only:
            sql += " WHERE active = 1"

        sql += " ORDER BY id DESC"

        rows = con.execute(sql).fetchall()

        result = []

        for row in rows:
            item = dict(row)

            item["attributes"] = normalize_attributes(
                item.get("attributes")
            )

            item["category_name"] = get_category_name(
                item.get("category")
            )

            result.append(item)

        return result


def get_product(product_id):
    with connect() as con:

        row = con.execute(
            "SELECT * FROM products WHERE id = ?",
            (int(product_id),)
        ).fetchone()

        if not row:
            return None

        item = dict(row)

        item["attributes"] = normalize_attributes(
            item.get("attributes")
        )

        item["category_name"] = get_category_name(
            item.get("category")
        )

        return item


def update_product(product_id, **fields):

    allowed = {
        "title",
        "description",
        "image_file_id",
        "active",
        "category",
        "attributes",
        "original_caption",
    }

    data = {}

    for key, value in fields.items():

        if key not in allowed:
            continue

        if key == "attributes":
            value = json_dumps(
                normalize_attributes(value)
            )

        if key == "category":
            value = str(value or "other").strip()

        data[key] = value

    if not data:
        return False

    data["updated_at"] = now()

    with connect() as con:

        available = columns(
            con,
            "products"
        )

        data = {
            key: value
            for key, value in data.items()
            if key in available
        }

        assignments = ", ".join(
            "{} = ?".format(key)
            for key in data
        )

        cursor = con.execute(
            "UPDATE products SET {} WHERE id = ?".format(
                assignments
            ),
            list(data.values()) + [
                int(product_id)
            ]
        )

        return cursor.rowcount > 0



# =========================================================
# ثبت محصول از کپشن و چند تصویر
# =========================================================

def _bundle_components(con, bundle_variant_id):
    return con.execute(
        """
        SELECT component_variant_id, quantity
        FROM variant_bundle_components
        WHERE bundle_variant_id = ?
        ORDER BY component_variant_id
        """,
        (int(bundle_variant_id),)
    ).fetchall()


def _effective_variant_stock(con, variant_id, stored_stock=None):
    components = _bundle_components(con, variant_id)
    if not components:
        if stored_stock is not None:
            return max(0, int(stored_stock or 0))
        row = con.execute(
            "SELECT stock FROM variants WHERE id = ?",
            (int(variant_id),)
        ).fetchone()
        return max(0, int(row["stock"] or 0)) if row else 0

    available = []
    for component in components:
        row = con.execute(
            "SELECT stock, active FROM variants WHERE id = ?",
            (int(component["component_variant_id"]),)
        ).fetchone()
        required = int(component["quantity"])
        if not row or not row["active"] or required < 1:
            return 0
        available.append(max(0, int(row["stock"] or 0)) // required)

    return min(available) if available else 0


def _change_variant_stock(con, variant_id, delta):
    """Change stock atomically; bundle variants consume/restore their components."""
    variant_id = int(variant_id)
    delta = int(delta)
    if delta == 0:
        return True

    components = _bundle_components(con, variant_id)
    if components:
        changes = [
            (int(item["component_variant_id"]), abs(delta) * int(item["quantity"]))
            for item in components
        ]
    else:
        changes = [(variant_id, abs(delta))]

    # Validate every component before changing any stock.
    for component_id, amount in changes:
        row = con.execute(
            "SELECT stock FROM variants WHERE id = ?",
            (component_id,)
        ).fetchone()
        if not row:
            return False
        if delta < 0 and int(row["stock"] or 0) < amount:
            return False

    for component_id, amount in changes:
        if delta < 0:
            cursor = con.execute(
                "UPDATE variants SET stock = stock - ? WHERE id = ? AND stock >= ?",
                (amount, component_id, amount)
            )
        else:
            cursor = con.execute(
                "UPDATE variants SET stock = stock + ? WHERE id = ?",
                (amount, component_id)
            )
        if cursor.rowcount != 1:
            raise RuntimeError("تغییر موجودی یکی از اجزای محصول ناموفق بود.")

    return True




def create_product_from_intake(
    title, description, original_caption, category,
    attributes, variant_title, price, stock, image_file_ids,
    bundle_components=None
):
    title = str(title or "").strip()
    description = str(description or "")
    original_caption = str(original_caption or "")
    category = str(category or "other").strip()
    variant_title = str(variant_title or "پیش‌فرض").strip()
    price, stock = int(price), int(stock)
    attributes = normalize_attributes(attributes)
    image_file_ids = [str(x).strip() for x in (image_file_ids or []) if str(x).strip()]
    components = bundle_components or []
    if not title or not variant_title or price <= 0 or stock < 0 or not image_file_ids:
        raise ValueError("اطلاعات محصول نامعتبر است.")
    if components:
        if len(components) < 2:
            raise ValueError("ست باید حداقل دو جزء داشته باشد.")
        seen_titles = set()
        for c in components:
            if not isinstance(c, dict):
                raise ValueError("ساختار یکی از اجزای ست نامعتبر است.")
            c["title"] = str(c.get("title") or "").strip()
            c["price"] = int(c.get("price") or 0)
            c["stock"] = int(c.get("stock", -1))
            normalized_title = " ".join(c["title"].casefold().split())
            if not normalized_title:
                raise ValueError("نام اجزای ست نمی‌تواند خالی باشد.")
            if normalized_title in seen_titles:
                raise ValueError("نام اجزای ست تکراری است؛ نام هر جزء را متفاوت وارد کنید.")
            seen_titles.add(normalized_title)
            if c["price"] <= 0 or c["stock"] < 0:
                raise ValueError("اطلاعات یکی از اجزای ست نامعتبر است.")
    timestamp = now()
    with connect() as con:
        product_id = insert_dynamic(con, "products", {
            "title": title, "description": description,
            "original_caption": original_caption,
            "image_file_id": image_file_ids[0], "category": category,
            "attributes": json_dumps(attributes), "active": 1,
            "created_at": timestamp, "updated_at": timestamp,
        })
        if components:
            ids = []
            for c in components:
                ids.append(insert_dynamic(con, "variants", {
                    "product_id": product_id, "title": "فقط " + c["title"],
                    "price": c["price"], "stock": c["stock"],
                    "attributes": json_dumps({}), "active": 1, "created_at": timestamp,
                }))
            bundle_id = insert_dynamic(con, "variants", {
                "product_id": product_id, "title": "خرید کل ست",
                "price": price, "stock": 0, "attributes": json_dumps({}),
                "active": 1, "created_at": timestamp,
            })
            for cid in ids:
                con.execute("INSERT INTO variant_bundle_components(bundle_variant_id, component_variant_id, quantity) VALUES (?, ?, 1)", (bundle_id, cid))
        else:
            insert_dynamic(con, "variants", {
                "product_id": product_id, "title": variant_title,
                "price": price, "stock": stock,
                "attributes": json_dumps({}), "active": 1, "created_at": timestamp,
            })
        for position, file_id in enumerate(image_file_ids):
            insert_dynamic(con, "product_images", {
                "product_id": product_id, "file_id": file_id,
                "position": position, "created_at": timestamp,
            })
    return product_id



def get_product_images(product_id):
    product_id = int(product_id)
    with connect() as con:
        rows = con.execute(
            """
            SELECT file_id FROM product_images
            WHERE product_id = ?
            ORDER BY position, id
            """,
            (product_id,)
        ).fetchall()
        images = [
            str(row["file_id"]).strip()
            for row in rows
            if str(row["file_id"] or "").strip()
        ]
        if images:
            return images
        row = con.execute(
            "SELECT image_file_id FROM products WHERE id = ?",
            (product_id,)
        ).fetchone()
        fallback = str(row["image_file_id"] or "").strip() if row else ""
        return [fallback] if fallback else []


def save_product_images(product_id, image_file_ids):
    product_id = int(product_id)
    image_file_ids = [
        str(item).strip() for item in (image_file_ids or [])
        if str(item).strip()
    ]
    if not image_file_ids:
        return False

    timestamp = now()
    with connect() as con:
        exists = con.execute(
            "SELECT id FROM products WHERE id = ?",
            (product_id,)
        ).fetchone()
        if not exists:
            return False
        con.execute(
            "DELETE FROM product_images WHERE product_id = ?",
            (product_id,)
        )
        for position, file_id in enumerate(image_file_ids):
            insert_dynamic(
                con, "product_images",
                {
                    "product_id": product_id,
                    "file_id": file_id,
                    "position": position,
                    "created_at": timestamp,
                }
            )
        con.execute(
            """
            UPDATE products SET image_file_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (image_file_ids[0], timestamp, product_id)
        )
    return True


def toggle_product(product_id):

    with connect() as con:

        cursor = con.execute("""
            UPDATE products
            SET active = CASE
                WHEN active = 1 THEN 0
                ELSE 1
            END,
            updated_at = ?
            WHERE id = ?
        """, (
            now(),
            int(product_id)
        ))

        return cursor.rowcount > 0


# =========================================================
# تنوع محصولات
# =========================================================

def get_variants(product_id, active_only=True):
    with connect() as con:
        sql = "SELECT * FROM variants WHERE product_id = ?"
        if active_only:
            sql += " AND active = 1"
        sql += " ORDER BY id"
        rows = con.execute(sql, (int(product_id),)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["attributes"] = normalize_attributes(item.get("attributes"))
            item["stock"] = _effective_variant_stock(con, item["id"], item.get("stock"))
            result.append(item)
        return result


def get_variant(variant_id):
    with connect() as con:
        row = con.execute("SELECT * FROM variants WHERE id = ?", (int(variant_id),)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["attributes"] = normalize_attributes(item.get("attributes"))
        item["stock"] = _effective_variant_stock(con, item["id"], item.get("stock"))
        return item



def update_variant(variant_id, **fields):

    allowed = {
        "title",
        "price",
        "stock",
        "active",
        "attributes",
    }

    data = {}

    for key, value in fields.items():

        if key not in allowed:
            continue

        if key == "attributes":
            value = json_dumps(
                normalize_attributes(value)
            )

        data[key] = value

    if not data:
        return False

    for key in ("price", "stock"):

        if key in data:

            data[key] = int(data[key])

            if data[key] < 0:
                raise ValueError(
                    "قیمت و موجودی نمی‌توانند منفی باشند."
                )

    with connect() as con:

        if "stock" in data:
            is_bundle = con.execute(
                "SELECT 1 FROM variant_bundle_components WHERE bundle_variant_id = ? LIMIT 1",
                (int(variant_id),)
            ).fetchone()
            if is_bundle:
                raise ValueError("موجودی کل ست از موجودی اجزای آن محاسبه می‌شود؛ موجودی اجزا را جداگانه تغییر دهید.")

        available = columns(
            con,
            "variants"
        )

        data = {
            key: value
            for key, value in data.items()
            if key in available
        }

        assignments = ", ".join(
            "{} = ?".format(key)
            for key in data
        )

        cursor = con.execute(
            "UPDATE variants SET {} WHERE id = ?".format(
                assignments
            ),
            list(data.values()) + [
                int(variant_id)
            ]
        )

        return cursor.rowcount > 0


def toggle_variant(variant_id):

    variant = get_variant(variant_id)

    if not variant:
        return False

    return update_variant(
        variant_id,
        active=(
            0
            if int(variant.get("active", 0))
            else 1
        )
    )


def add_variant(
    product_id,
    title,
    price,
    stock,
    attributes=None
):
    title = str(title).strip()

    if not title:
        raise ValueError(
            "نام تنوع الزامی است."
        )

    price = int(price)
    stock = int(stock)

    if price < 0 or stock < 0:
        raise ValueError(
            "قیمت و موجودی نمی‌توانند منفی باشند."
        )

    attributes = normalize_attributes(
        attributes
    )

    timestamp = now()

    with connect() as con:

        return insert_dynamic(
            con,
            "variants",
            {
                "product_id": int(product_id),
                "title": title,
                "price": price,
                "stock": stock,
                "attributes": json_dumps(
                    attributes
                ),
                "active": 1,
                "created_at": timestamp,
            }
        )


# =========================================================
# نمایش مشخصات محصول
# =========================================================

def product_attributes(product_id):

    product = get_product(product_id)

    if not product:
        return {}

    return normalize_attributes(
        product.get("attributes")
    )


def variant_attributes(variant_id):

    variant = get_variant(variant_id)

    if not variant:
        return {}

    return normalize_attributes(
        variant.get("attributes")
    )


def product_full_details(product_id):

    product = get_product(product_id)

    if not product:
        return None

    product["variants"] = get_variants(
        product_id,
        active_only=False
    )

    return product


# =========================================================
# سبد خرید
# =========================================================

def add_cart(user_id, variant_id, quantity=1):

    user_id = int(user_id)
    variant_id = int(variant_id)
    quantity = int(quantity)

    if quantity < 1:
        raise ValueError(
            "تعداد نامعتبر است."
        )

    with connect() as con:

        variant = con.execute("""
            SELECT
                v.*,
                p.active AS product_active
            FROM variants v
            JOIN products p
                ON p.id = v.product_id
            WHERE v.id = ?
        """, (
            variant_id,
        )).fetchone()

        if (
            not variant
            or not variant["active"]
            or not variant["product_active"]
        ):
            raise ValueError(
                "این تنوع در دسترس نیست."
            )

        current = con.execute("""
            SELECT quantity
            FROM carts
            WHERE user_id = ?
              AND variant_id = ?
        """, (
            user_id,
            variant_id
        )).fetchone()

        new_quantity = quantity + (
            int(current["quantity"])
            if current
            else 0
        )

        available_stock = _effective_variant_stock(con, variant_id, variant["stock"])
        if new_quantity > available_stock:
            raise ValueError(
                "موجودی کافی نیست."
            )

        if current:

            con.execute("""
                UPDATE carts
                SET quantity = ?,
                    updated_at = ?
                WHERE user_id = ?
                  AND variant_id = ?
            """, (
                new_quantity,
                now(),
                user_id,
                variant_id
            ))

        else:

            insert_dynamic(
                con,
                "carts",
                {
                    "user_id": user_id,
                    "variant_id": variant_id,
                    "quantity": new_quantity,
                    "updated_at": now(),
                }
            )

        return True


def cart(user_id):

    with connect() as con:

        rows = con.execute("""
            SELECT
                c.variant_id,
                c.quantity,
                v.title AS variant_title,
                v.price,
                v.stock,
                v.product_id,
                p.title AS product_title,
                p.category,
                p.attributes AS product_attributes,
                v.attributes AS variant_attributes,
                (v.price * c.quantity) AS line_total
            FROM carts c
            JOIN variants v
                ON v.id = c.variant_id
            JOIN products p
                ON p.id = v.product_id
            WHERE c.user_id = ?
            ORDER BY c.rowid
        """, (
            int(user_id),
        )).fetchall()

        result = []

        for row in rows:

            item = dict(row)

            item["product_attributes"] = (
                normalize_attributes(
                    item.get("product_attributes")
                )
            )

            item["variant_attributes"] = (
                normalize_attributes(
                    item.get("variant_attributes")
                )
            )

            item["stock"] = _effective_variant_stock(con, item["variant_id"], item.get("stock"))
            result.append(item)

        return result


def clear_cart(user_id):

    with connect() as con:

        con.execute(
            "DELETE FROM carts WHERE user_id = ?",
            (int(user_id),)
        )


# =========================================================
# وضعیت کاربران
# =========================================================

def set_state(user_id, state, payload=None):

    if payload is None:
        payload = {}

    if isinstance(payload, str):

        serialized = payload

    else:

        serialized = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":")
        )

    with connect() as con:

        con.execute("""
            INSERT INTO user_state(
                user_id,
                state,
                payload
            )
            VALUES (?, ?, ?)

            ON CONFLICT(user_id)
            DO UPDATE SET
                state = excluded.state,
                payload = excluded.payload
        """, (
            int(user_id),
            str(state),
            serialized
        ))


def get_state(user_id):

    with connect() as con:

        row = con.execute("""
            SELECT state, payload
            FROM user_state
            WHERE user_id = ?
        """, (
            int(user_id),
        )).fetchone()

        if not row:
            return None

        raw = row["payload"]

        try:

            payload = (
                json.loads(raw)
                if raw
                else {}
            )

        except (
            TypeError,
            ValueError,
            json.JSONDecodeError
        ):
            payload = {}

        if not isinstance(payload, dict):
            payload = {}

        return {
            "state": row["state"],
            "payload": payload
        }


def clear_state(user_id):

    with connect() as con:

        con.execute(
            "DELETE FROM user_state WHERE user_id = ?",
            (int(user_id),)
        )


# =========================================================
# سفارش‌ها
# =========================================================

def create_order(user_id, order_info):

    user_id = int(user_id)
    order_info = order_info or {}

    with connect() as con:

        con.execute("BEGIN IMMEDIATE")

        items = con.execute("""
            SELECT
                c.variant_id,
                c.quantity,
                v.product_id,
                v.title AS variant_title,
                v.price,
                v.stock,
                v.attributes AS variant_attributes,
                p.title AS product_title,
                p.attributes AS product_attributes,
                p.active AS product_active,
                v.active AS variant_active
            FROM carts c
            JOIN variants v
                ON v.id = c.variant_id
            JOIN products p
                ON p.id = v.product_id
            WHERE c.user_id = ?
        """, (
            user_id,
        )).fetchall()

        if not items:
            raise ValueError(
                "سبد خرید خالی است."
            )

        # Aggregate physical stock demand across standalone and bundle rows.
        required_stock = {}
        for item in items:
            quantity = int(item["quantity"])
            if quantity < 1:
                raise ValueError("تعداد یکی از محصولات نامعتبر است.")
            components = _bundle_components(con, int(item["variant_id"]))
            if components:
                for component in components:
                    component_id = int(component["component_variant_id"])
                    required_stock[component_id] = (
                        required_stock.get(component_id, 0)
                        + quantity * int(component["quantity"])
                    )
            else:
                variant_id = int(item["variant_id"])
                required_stock[variant_id] = (
                    required_stock.get(variant_id, 0) + quantity
                )

        for component_id, required in required_stock.items():
            stock_row = con.execute(
                "SELECT stock FROM variants WHERE id = ?",
                (component_id,)
            ).fetchone()
            if not stock_row or int(stock_row["stock"] or 0) < required:
                raise ValueError(
                    "موجودی ترکیبی سبد کافی نیست؛ تعداد محصولات را بررسی کنید."
                )

        total = 0

        for item in items:

            if (
                not item["product_active"]
                or not item["variant_active"]
            ):
                raise ValueError(
                    "یکی از محصولات دیگر فعال نیست."
                )

            if (
                int(item["quantity"]) < 1
                or _effective_variant_stock(con, item["variant_id"], item["stock"]) < int(item["quantity"])
            ):
                raise ValueError(
                    "موجودی یکی از محصولات کافی نیست."
                )

            total += (
                int(item["price"])
                * int(item["quantity"])
            )

        shipping_cost = int(
            order_info.get(
                "shipping_cost",
                0
            ) or 0
        )

        if shipping_cost < 0:
            raise ValueError(
                "هزینه ارسال نامعتبر است."
            )

        final_total = (
            total + shipping_cost
        )

        timestamp = now()

        recipient = str(
            order_info.get(
                "recipient_name",
                ""
            )
        ).strip()

        order_id = insert_dynamic(
            con,
            "orders",
            {
                "user_id": user_id,
                "status": "pending",
                "total": total,
                "receiver_name": recipient,
                "recipient_name": recipient,
                "phone": str(
                    order_info.get(
                        "phone",
                        ""
                    )
                ).strip(),
                "postal_code": str(
                    order_info.get(
                        "postal_code",
                        ""
                    )
                ).strip(),
                "address": str(
                    order_info.get(
                        "address",
                        ""
                    )
                ).strip(),
                "shipping_method": str(
                    order_info.get(
                        "shipping_method",
                        ""
                    )
                ),
                "shipping_cost": shipping_cost,
                "final_total": final_total,
                "payment_status": "unpaid",
                "created_at": timestamp,
                "updated_at": timestamp,
            }
        )

        for item in items:

            quantity = int(
                item["quantity"]
            )

            variant_id = int(
                item["variant_id"]
            )

            unit_price = int(
                item["price"]
            )

            line_total = (
                unit_price * quantity
            )

            if not _change_variant_stock(con, variant_id, -quantity):
                raise ValueError(
                    "موجودی محصول تغییر کرده است. دوباره تلاش کنید."
                )

            insert_dynamic(
                con,
                "order_items",
                {
                    "order_id": order_id,
                    "product_id": item["product_id"],
                    "variant_id": variant_id,
                    "product_title": item["product_title"],
                    "variant_title": item["variant_title"],
                    "unit_price": unit_price,
                    "price": unit_price,
                    "quantity": quantity,
                    "line_total": line_total,
                }
            )

        con.execute(
            "DELETE FROM carts WHERE user_id = ?",
            (user_id,)
        )

        return order_id


def get_order(order_id):

    with connect() as con:

        row = con.execute(
            "SELECT * FROM orders WHERE id = ?",
            (int(order_id),)
        ).fetchone()

        return (
            dict(row)
            if row
            else None
        )


def get_order_items(order_id):

    with connect() as con:

        rows = con.execute("""
            SELECT
                oi.*,
                p.category AS product_category,
                p.attributes AS product_attributes,
                v.attributes AS variant_attributes
            FROM order_items oi
            LEFT JOIN products p
                ON p.id = oi.product_id
            LEFT JOIN variants v
                ON v.id = oi.variant_id
            WHERE oi.order_id = ?
            ORDER BY oi.id
        """, (
            int(order_id),
        )).fetchall()

        return [
            dict(row)
            for row in rows
        ]


def submit_receipt(
    order_id,
    user_id,
    file_id
):

    order_id = int(order_id)
    user_id = int(user_id)
    file_id = str(file_id).strip()

    if not file_id:
        return False

    with connect() as con:

        con.execute("BEGIN IMMEDIATE")

        order = con.execute("""
            SELECT id, payment_status
            FROM orders
            WHERE id = ?
              AND user_id = ?
        """, (
            order_id,
            user_id
        )).fetchone()

        if not order:
            return False

        if order["payment_status"] in (
            "approved",
            "rejected"
        ):
            return False

        timestamp = now()

        con.execute("""
            UPDATE orders
            SET receipt_file_id = ?,
                payment_status = 'review',
                updated_at = ?
            WHERE id = ?
              AND user_id = ?
        """, (
            file_id,
            timestamp,
            order_id,
            user_id
        ))

        existing = con.execute("""
            SELECT id
            FROM payment_receipts
            WHERE order_id = ?
              AND file_id = ?
            LIMIT 1
        """, (
            order_id,
            file_id
        )).fetchone()

        if existing:

            con.execute("""
                UPDATE payment_receipts
                SET status = 'review',
                    created_at = ?,
                    reviewed_at = ''
                WHERE id = ?
            """, (
                timestamp,
                existing["id"]
            ))

        else:

            insert_dynamic(
                con,
                "payment_receipts",
                {
                    "order_id": order_id,
                    "user_id": user_id,
                    "file_id": file_id,
                    "status": "review",
                    "created_at": timestamp,
                }
            )

        return True


def approve_order(order_id):

    order_id = int(order_id)

    with connect() as con:

        con.execute("BEGIN IMMEDIATE")

        order = con.execute("""
            SELECT id, payment_status
            FROM orders
            WHERE id = ?
        """, (
            order_id,
        )).fetchone()

        if (
            not order
            or order["payment_status"] != "review"
        ):
            return False

        timestamp = now()

        cursor = con.execute("""
            UPDATE orders
            SET payment_status = 'approved',
                status = 'processing',
                updated_at = ?
            WHERE id = ?
              AND payment_status = 'review'
        """, (
            timestamp,
            order_id
        ))

        if cursor.rowcount != 1:
            return False

        con.execute("""
            UPDATE payment_receipts
            SET status = 'approved',
                reviewed_at = ?
            WHERE order_id = ?
        """, (
            timestamp,
            order_id
        ))

        return True


def reject_order(order_id):

    order_id = int(order_id)

    with connect() as con:

        con.execute("BEGIN IMMEDIATE")

        order = con.execute("""
            SELECT id, payment_status
            FROM orders
            WHERE id = ?
        """, (
            order_id,
        )).fetchone()

        if (
            not order
            or order["payment_status"] != "review"
        ):
            return False

        items = con.execute("""
            SELECT variant_id, quantity
            FROM order_items
            WHERE order_id = ?
        """, (
            order_id,
        )).fetchall()

        timestamp = now()

        for item in items:

            if item["variant_id"] is not None:

                if not _change_variant_stock(con, int(item["variant_id"]), int(item["quantity"])):
                    raise RuntimeError("بازگرداندن موجودی سفارش ناموفق بود.")

        cursor = con.execute("""
            UPDATE orders
            SET payment_status = 'rejected',
                status = 'rejected',
                updated_at = ?
            WHERE id = ?
              AND payment_status = 'review'
        """, (
            timestamp,
            order_id
        ))

        if cursor.rowcount != 1:
            raise RuntimeError(
                "تغییر وضعیت سفارش انجام نشد."
            )

        con.execute("""
            UPDATE payment_receipts
            SET status = 'rejected',
                reviewed_at = ?
            WHERE order_id = ?
        """, (
            timestamp,
            order_id
        ))

        return True


def get_user_orders(user_id):

    with connect() as con:

        rows = con.execute("""
            SELECT *
            FROM orders
            WHERE user_id = ?
            ORDER BY id DESC
        """, (
            int(user_id),
        )).fetchall()

        return [
            dict(row)
            for row in rows
        ]


def get_admin_orders(limit=100):

    limit = max(
        1,
        min(int(limit), 500)
    )

    with connect() as con:

        rows = con.execute("""
            SELECT *
            FROM orders
            ORDER BY id DESC
            LIMIT ?
        """, (
            limit,
        )).fetchall()

        return [
            dict(row)
            for row in rows
        ]


# =========================================================
# امنیت مدیریت
# =========================================================

def admin_security(user_id):

    user_id = int(user_id)

    with connect() as con:

        session_column = (
            security_session_column(con)
        )

        con.execute("""
            INSERT OR IGNORE INTO admin_security
                (
                    user_id,
                    failed_attempts,
                    locked_until
                )
            VALUES (?, 0, 0)
        """, (
            user_id,
        ))

        row = con.execute("""
            SELECT *
            FROM admin_security
            WHERE user_id = ?
        """, (
            user_id,
        )).fetchone()

        result = dict(row)

        result["session_until"] = result.get(
            session_column,
            0
        )

        return result


def failed_admin_login(user_id):

    user_id = int(user_id)
    timestamp = int(time.time())

    with connect() as con:

        session_column = (
            security_session_column(con)
        )

        con.execute("BEGIN IMMEDIATE")

        con.execute("""
            INSERT OR IGNORE INTO admin_security
                (
                    user_id,
                    failed_attempts,
                    locked_until
                )
            VALUES (?, 0, 0)
        """, (
            user_id,
        ))

        row = con.execute("""
            SELECT *
            FROM admin_security
            WHERE user_id = ?
        """, (
            user_id,
        )).fetchone()

        if int(
            row["locked_until"] or 0
        ) > timestamp:

            return {
                "locked": True,
                "locked_until": int(
                    row["locked_until"]
                ),
                "attempts": int(
                    row["failed_attempts"]
                ),
            }

        attempts = (
            int(
                row["failed_attempts"] or 0
            ) + 1
        )

        locked_until = (
            timestamp + 1200
            if attempts >= 3
            else 0
        )

        if locked_until:
            attempts = 0

        con.execute("""
            UPDATE admin_security
            SET failed_attempts = ?,
                locked_until = ?,
                {} = 0
            WHERE user_id = ?
        """.format(session_column), (
            attempts,
            locked_until,
            user_id
        ))

        return {
            "locked": bool(
                locked_until
            ),
            "locked_until": locked_until,
            "attempts": attempts,
        }


def admin_login_ok(user_id):

    user_id = int(user_id)
    timestamp = int(time.time())

    with connect() as con:

        session_column = (
            security_session_column(con)
        )

        con.execute("""
            INSERT OR IGNORE INTO admin_security
                (
                    user_id,
                    failed_attempts,
                    locked_until
                )
            VALUES (?, 0, 0)
        """, (
            user_id,
        ))

        con.execute("""
            UPDATE admin_security
            SET failed_attempts = 0,
                locked_until = 0,
                {} = ?
            WHERE user_id = ?
        """.format(session_column), (
            timestamp + 1200,
            user_id
        ))


def admin_session_valid(user_id):

    user_id = int(user_id)
    timestamp = int(time.time())

    with connect() as con:

        session_column = (
            security_session_column(con)
        )

        row = con.execute("""
            SELECT locked_until, {}
            FROM admin_security
            WHERE user_id = ?
        """.format(session_column), (
            user_id,
        )).fetchone()

        return bool(
            row
            and int(
                row[session_column] or 0
            ) > timestamp
            and int(
                row["locked_until"] or 0
            ) <= timestamp
        )


def admin_logout(user_id):

    with connect() as con:

        session_column = (
            security_session_column(con)
        )

        con.execute("""
            UPDATE admin_security
            SET {} = 0
            WHERE user_id = ?
        """.format(session_column), (
            int(user_id),
        ))


def admin_log(
    user_id,
    action,
    details=""
):

    with connect() as con:

        available = columns(
            con,
            "admin_logs"
        )

        admin_column = (
            "admin_id"
            if "admin_id" in available
            else "user_id"
        )

        insert_dynamic(
            con,
            "admin_logs",
            {
                admin_column: int(user_id),
                "action": str(action),
                "details": str(details),
                "created_at": now(),
            }
        )


# =========================================================
# گزارش و تنظیمات
# =========================================================

def sales_report():

    with connect() as con:

        row = con.execute("""
            SELECT
                COUNT(*) AS orders_count,
                COALESCE(
                    SUM(
                        CASE
                            WHEN payment_status = 'approved'
                            THEN COALESCE(
                                final_total,
                                total,
                                0
                            )
                            ELSE 0
                        END
                    ),
                    0
                ) AS sales_total
            FROM orders
        """).fetchone()

        return {
            "orders_count": int(
                row["orders_count"] or 0
            ),
            "sales_total": int(
                row["sales_total"] or 0
            ),
        }


def customers_count():

    with connect() as con:

        row = con.execute("""
            SELECT COUNT(DISTINCT user_id) AS count
            FROM orders
        """).fetchone()

        return int(
            row["count"] or 0
        )


def get_setting(key, default=None):

    with connect() as con:

        row = con.execute("""
            SELECT value
            FROM settings
            WHERE key = ?
        """, (
            str(key),
        )).fetchone()

        return (
            row["value"]
            if row
            else default
        )


def set_setting(key, value):

    with connect() as con:

        con.execute("""
            INSERT INTO settings(key, value)
            VALUES (?, ?)

            ON CONFLICT(key)
            DO UPDATE SET
                value = excluded.value
        """, (
            str(key),
            str(value)
        ))


# =========================================================
# پروفایل مشتری
# =========================================================

def get_customer_profile(user_id):

    with connect() as con:

        row = con.execute("""
            SELECT *
            FROM customers
            WHERE user_id = ?
        """, (
            int(user_id),
        )).fetchone()

        return (
            dict(row)
            if row
            else None
        )


def save_customer_profile(
    user_id,
    first_name,
    last_name,
    national_id,
    phone
):

    timestamp = now()

    with connect() as con:

        con.execute("""
            INSERT INTO customers (
                user_id,
                first_name,
                last_name,
                national_id,
                phone,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)

            ON CONFLICT(user_id)
            DO UPDATE SET
                first_name = excluded.first_name,
                last_name = excluded.last_name,
                national_id = excluded.national_id,
                phone = excluded.phone,
                updated_at = excluded.updated_at
        """, (
            int(user_id),
            str(first_name).strip(),
            str(last_name).strip(),
            str(national_id).strip(),
            str(phone).strip(),
            timestamp,
            timestamp
        ))

    return True