import json
import sqlite3
import re
import discount_engine
import time
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta, timedelta


DB = Path(__file__).parent / "data" / "store.db"


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect():
    # Tests and migration tools may override DB with either str or Path.
    db_path = Path(DB)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(
        str(db_path),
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
        CREATE TABLE IF NOT EXISTS discount_campaigns (
          id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'draft', starts_at TEXT DEFAULT '', ends_at TEXT DEFAULT '',
          priority INTEGER NOT NULL DEFAULT 0, allow_stacking INTEGER NOT NULL DEFAULT 0,
          max_uses INTEGER NOT NULL DEFAULT 0, max_uses_per_customer INTEGER NOT NULL DEFAULT 0,
          created_at TEXT DEFAULT '', updated_at TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS campaign_studio_queue (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          campaign_id INTEGER NOT NULL,
          product_id INTEGER NOT NULL,
          variant_id INTEGER NOT NULL,
          item_json TEXT NOT NULL DEFAULT '{}',
          image_file_id TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'ready' CHECK(status IN ('ready','published')),
          published_at TEXT DEFAULT '',
          created_at TEXT DEFAULT '',
          updated_at TEXT DEFAULT '',
          UNIQUE(campaign_id, variant_id),
          FOREIGN KEY(campaign_id) REFERENCES discount_campaigns(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_campaign_studio_queue_status
          ON campaign_studio_queue(campaign_id,status,id);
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
          starts_at TEXT DEFAULT '', ends_at TEXT DEFAULT '', created_at TEXT DEFAULT '',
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
        CREATE TABLE IF NOT EXISTS campaign_redemptions (
          id INTEGER PRIMARY KEY AUTOINCREMENT, campaign_id INTEGER NOT NULL,
          order_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
          status TEXT NOT NULL DEFAULT 'reserved' CHECK(status IN ('reserved','consumed','released')),
          created_at TEXT DEFAULT '', updated_at TEXT DEFAULT '',
          UNIQUE(campaign_id,order_id),
          FOREIGN KEY(campaign_id) REFERENCES discount_campaigns(id),
          FOREIGN KEY(order_id) REFERENCES orders(id)
        );
        CREATE INDEX IF NOT EXISTS idx_campaign_redemptions_campaign_status
          ON campaign_redemptions(campaign_id,status);
        CREATE TABLE IF NOT EXISTS order_discounts (
          id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
          campaign_id INTEGER, rule_id INTEGER, code_id INTEGER, title TEXT NOT NULL,
          kind TEXT NOT NULL, amount INTEGER NOT NULL, snapshot_json TEXT NOT NULL DEFAULT '{}',
          created_at TEXT DEFAULT '', FOREIGN KEY(order_id) REFERENCES orders(id)
        );
        CREATE TABLE IF NOT EXISTS discount_settings (
          key TEXT PRIMARY KEY, value INTEGER NOT NULL DEFAULT 0
        );
        """)

        # Additive migration: preserve all existing queued images and captions.
        add_column(con, "campaign_studio_queue", "custom_caption", "TEXT NOT NULL DEFAULT ''")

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
            "min_profit_amount": "INTEGER NOT NULL DEFAULT 0",
            "min_margin_bps": "INTEGER NOT NULL DEFAULT 0",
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

            "discount_codes": {
                "created_at": "TEXT DEFAULT ''",
            },
            "discount_campaigns": {
                "max_uses": "INTEGER NOT NULL DEFAULT 0",
                "max_uses_per_customer": "INTEGER NOT NULL DEFAULT 0",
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
        "min_profit_amount",
        "min_margin_bps",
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
        "cost_price",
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
                v.cost_price,
                p.category AS category,
                p.min_profit_amount,
                p.min_margin_bps,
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


def _discount_cost_for_variant(con, variant_id, stored_cost):
    components = _bundle_components(con, int(variant_id))
    if not components:
        return None if stored_cost is None else int(stored_cost)
    total = 0
    for component in components:
        row = con.execute(
            "SELECT cost_price FROM variants WHERE id=?",
            (int(component["component_variant_id"]),)
        ).fetchone()
        if not row or row["cost_price"] is None:
            return None
        total += int(row["cost_price"]) * int(component["quantity"])
    return total


def _discount_quote_in_transaction(con, user_id, items, shipping_cost):
    code_row = con.execute(
        "SELECT code FROM cart_discount_codes WHERE user_id=?", (int(user_id),)
    ).fetchone()
    code = discount_engine.normalize_code(code_row["code"] if code_row else "")
    code_record = None
    if code:
        code_record = con.execute("""
            SELECT dc.*, r.status AS rule_status, c.status AS campaign_status
            FROM discount_codes dc
            JOIN discount_rules r ON r.id=dc.rule_id
            JOIN discount_campaigns c ON c.id=dc.campaign_id
            WHERE dc.normalized_code=?
        """, (code,)).fetchone()
        if not code_record or code_record["status"] != "active" or code_record["rule_status"] != "active" or code_record["campaign_status"] not in ("active", "scheduled"):
            raise ValueError("کد تخفیف معتبر یا فعال نیست.")
        used = con.execute(
            "SELECT COUNT(*) AS n FROM discount_redemptions WHERE code_id=? AND status IN ('reserved','consumed')",
            (code_record["id"],)
        ).fetchone()["n"]
        personal = con.execute(
            "SELECT COUNT(*) AS n FROM discount_redemptions WHERE code_id=? AND user_id=? AND status IN ('reserved','consumed')",
            (code_record["id"], int(user_id))
        ).fetchone()["n"]
        if int(code_record["max_uses"] or 0) and int(used) >= int(code_record["max_uses"]):
            raise ValueError("ظرفیت استفاده از این کد تکمیل شده است.")
        if int(code_record["max_uses_per_customer"] or 0) and int(personal) >= int(code_record["max_uses_per_customer"]):
            raise ValueError("سقف استفاده شما از این کد تکمیل شده است.")

    rule_rows = con.execute("""
        SELECT r.*, c.title AS campaign_title, c.starts_at AS campaign_starts_at,
               c.ends_at AS campaign_ends_at, c.allow_stacking AS campaign_stacking,
               c.max_uses AS campaign_max_uses,
               c.max_uses_per_customer AS campaign_max_uses_per_customer
        FROM discount_rules r JOIN discount_campaigns c ON c.id=r.campaign_id
        WHERE r.status='active' AND c.status IN ('active','scheduled')
    """).fetchall()
    rules = []
    campaign_eligibility = {}
    for row in rule_rows:
        campaign_id = int(row["campaign_id"])
        if campaign_id not in campaign_eligibility:
            total_cap = int(row["campaign_max_uses"] or 0)
            customer_cap = int(row["campaign_max_uses_per_customer"] or 0)
            if total_cap or customer_cap:
                total_used = con.execute(
                    "SELECT COUNT(*) FROM campaign_redemptions WHERE campaign_id=? AND status IN ('reserved','consumed')",
                    (campaign_id,)
                ).fetchone()[0]
                customer_used = con.execute(
                    "SELECT COUNT(*) FROM campaign_redemptions WHERE campaign_id=? AND user_id=? AND status IN ('reserved','consumed')",
                    (campaign_id, int(user_id))
                ).fetchone()[0]
                campaign_eligibility[campaign_id] = not (
                    (total_cap and int(total_used) >= total_cap)
                    or (customer_cap and int(customer_used) >= customer_cap)
                )
            else:
                campaign_eligibility[campaign_id] = True
        if not campaign_eligibility[campaign_id]:
            continue
        rule = dict(row)
        rule["title"] = rule.get("campaign_title") or rule["title"]
        rule["starts_at"] = rule.get("campaign_starts_at") or ""
        rule["ends_at"] = rule.get("campaign_ends_at") or ""
        rule["allow_stacking"] = bool(rule.get("allow_stacking") and rule.get("campaign_stacking"))
        targets = con.execute(
            "SELECT target_type,target_id FROM discount_rule_targets WHERE rule_id=?",
            (rule["id"],)
        ).fetchall()
        rule["target_ids"] = [
            t["target_id"] if t["target_type"] == "category" else int(t["target_id"])
            for t in targets
        ]
        if rule.get("requires_code"):
            if code_record and int(code_record["rule_id"]) == int(rule["id"]):
                rule["code"] = code
                rule["code_starts_at"] = code_record["starts_at"] or ""
                rule["code_ends_at"] = code_record["ends_at"] or ""
            else:
                continue
        rules.append(rule)

    paid_before = con.execute(
        "SELECT 1 FROM orders WHERE user_id=? AND payment_status='approved' LIMIT 1",
        (int(user_id),)
    ).fetchone() is not None
    profit = {r["key"]: int(r["value"] or 0) for r in con.execute(
        "SELECT key,value FROM discount_settings"
    ).fetchall()}
    normalized_items = [{
        "variant_id": int(item["variant_id"]), "product_id": int(item["product_id"]),
        "category": item["category"], "quantity": int(item["quantity"]),
        "unit_price": int(item["price"]), "cost_price": _discount_cost_for_variant(con, item["variant_id"], item["cost_price"]),
        "min_profit_amount": item["min_profit_amount"], "min_margin_bps": item["min_margin_bps"],
    } for item in items]
    quote = discount_engine.calculate(
        normalized_items, rules, shipping_cost=shipping_cost, code=code or None,
        customer={"has_paid_order": paid_before}, settings=profit
    )
    if code and not any(int(a.get("rule_id") or 0) == int(code_record["rule_id"]) for a in quote["applied"]):
        raise ValueError("این کد برای شرایط فعلی سبد قابل استفاده نیست.")
    quote["code_record"] = dict(code_record) if code_record else None
    return quote



def create_order(user_id, order_info):

    expire_unpaid_discount_orders()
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
                v.cost_price,
                p.category AS category,
                p.min_profit_amount,
                p.min_margin_bps,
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

        shipping_cost = int(order_info.get("shipping_cost", 0) or 0)
        if shipping_cost < 0:
            raise ValueError("هزینه ارسال نامعتبر است.")
        quote = _discount_quote_in_transaction(con, user_id, items, shipping_cost)
        final_total = int(quote["final_total"])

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
                "discount_total": quote["discount_total"],
                "item_discount": quote["item_discount"],
                "cart_discount": quote["cart_discount"],
                "shipping_discount": quote["shipping_discount"],
                "discount_code": quote["code"] or "",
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

        for item_index, item in enumerate(items):

            quantity = int(
                item["quantity"]
            )

            variant_id = int(
                item["variant_id"]
            )

            unit_price = int(
                item["price"]
            )

            item_discount = int(quote["item_discounts"][item_index])
            line_total = max(0, unit_price * quantity - item_discount)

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
                    "original_unit_price": unit_price,
                    "item_discount": item_discount,
                    "cost_price_snapshot": _discount_cost_for_variant(con, variant_id, item["cost_price"]),
                }
            )

        for applied in quote["applied"]:
            con.execute("""
                INSERT INTO order_discounts
                (order_id,campaign_id,rule_id,code_id,title,kind,amount,snapshot_json,created_at)
                VALUES (?,?,?,?,?,?,?,?,?)
            """, (
                order_id, applied.get("campaign_id"), applied.get("rule_id"),
                int(quote["code_record"]["id"]) if quote["code_record"] and int(applied.get("rule_id") or 0) == int(quote["code_record"]["rule_id"]) else None,
                str(applied.get("title") or "تخفیف"), str(applied.get("kind") or ""),
                int(applied.get("amount") or 0), json.dumps(applied, ensure_ascii=False), timestamp
            ))
        campaign_ids = sorted({
            int(applied["campaign_id"])
            for applied in quote["applied"]
            if applied.get("campaign_id") is not None
        })
        for campaign_id in campaign_ids:
            con.execute("""
                INSERT INTO campaign_redemptions
                (campaign_id,order_id,user_id,status,created_at,updated_at)
                VALUES (?,?,?,'reserved',?,?)
            """, (campaign_id,order_id,user_id,timestamp,timestamp))
        if quote["code_record"]:
            cr = quote["code_record"]
            con.execute("""
                INSERT INTO discount_redemptions
                (code_id,rule_id,campaign_id,order_id,user_id,status,created_at,updated_at)
                VALUES (?,?,?,?,?,'reserved',?,?)
            """, (int(cr["id"]),int(cr["rule_id"]),int(cr["campaign_id"]),order_id,user_id,timestamp,timestamp))
        con.execute("DELETE FROM cart_discount_codes WHERE user_id=?", (user_id,))
        con.execute("DELETE FROM carts WHERE user_id = ?", (user_id,))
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

    expire_unpaid_discount_orders()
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
            "rejected",
            "expired"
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

        con.execute("UPDATE payment_receipts SET status='approved',reviewed_at=? WHERE order_id=?", (timestamp,order_id))
        redemption = con.execute("SELECT code_id FROM discount_redemptions WHERE order_id=? AND status='reserved'", (order_id,)).fetchone()
        if redemption:
            con.execute("UPDATE discount_redemptions SET status='consumed',updated_at=? WHERE order_id=? AND status='reserved'", (timestamp,order_id))
            con.execute("UPDATE discount_codes SET used_count=used_count+1 WHERE id=?", (redemption["code_id"],))
        con.execute("UPDATE campaign_redemptions SET status='consumed',updated_at=? WHERE order_id=? AND status='reserved'", (timestamp,order_id))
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

        con.execute("UPDATE payment_receipts SET status='rejected',reviewed_at=? WHERE order_id=?", (timestamp,order_id))
        con.execute("UPDATE discount_redemptions SET status='released',updated_at=? WHERE order_id=? AND status='reserved'", (timestamp,order_id))
        con.execute("UPDATE campaign_redemptions SET status='released',updated_at=? WHERE order_id=? AND status='reserved'", (timestamp,order_id))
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

def set_cart_discount_code(user_id, code):
    normalized = discount_engine.normalize_code(code)
    with connect() as con:
        if not normalized:
            con.execute("DELETE FROM cart_discount_codes WHERE user_id=?", (int(user_id),))
            return False
        con.execute("""
            INSERT INTO cart_discount_codes(user_id,code,updated_at) VALUES(?,?,?)
            ON CONFLICT(user_id) DO UPDATE SET code=excluded.code,updated_at=excluded.updated_at
        """, (int(user_id),normalized,now()))
    return True


def get_cart_discount_code(user_id):
    with connect() as con:
        row=con.execute("SELECT code FROM cart_discount_codes WHERE user_id=?",(int(user_id),)).fetchone()
        return row["code"] if row else ""


def create_discount_campaign(title, starts_at="", ends_at="", priority=0, allow_stacking=False,
                             max_uses=0, max_uses_per_customer=0):
    title = str(title or "").strip()
    if not title:
        raise ValueError("نام کمپین الزامی است.")
    max_uses = int(max_uses)
    max_uses_per_customer = int(max_uses_per_customer)
    if max_uses < 0 or max_uses_per_customer < 0:
        raise ValueError("سقف استفاده کمپین نمی‌تواند منفی باشد.")
    parsed_start = datetime.fromisoformat(str(starts_at).replace("Z", "+00:00")) if starts_at else None
    parsed_end = datetime.fromisoformat(str(ends_at).replace("Z", "+00:00")) if ends_at else None
    if parsed_start and parsed_start.tzinfo is None:
        parsed_start = parsed_start.replace(tzinfo=timezone.utc)
    if parsed_end and parsed_end.tzinfo is None:
        parsed_end = parsed_end.replace(tzinfo=timezone.utc)
    if parsed_start and parsed_end and parsed_end <= parsed_start:
        raise ValueError("زمان پایان کمپین باید بعد از زمان شروع باشد.")
    with connect() as con:
        cur = con.execute("""
            INSERT INTO discount_campaigns(
                title,status,starts_at,ends_at,priority,allow_stacking,
                max_uses,max_uses_per_customer,created_at,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)
        """, (
            title, "draft", str(starts_at or ""), str(ends_at or ""),
            int(priority), int(bool(allow_stacking)), max_uses,
            max_uses_per_customer, now(), now()
        ))
        return int(cur.lastrowid)


def create_discount_rule(campaign_id,title,discount_type,discount_value,scope="cart",min_order_amount=0,min_quantity=0,max_discount=0,requires_code=False,new_customer_only=False,allow_stacking=False,targets=None):
    title = str(title or "").strip()
    if not title:
        raise ValueError("عنوان قانون تخفیف الزامی است.")
    if discount_type not in ("percent","fixed") or scope not in ("product","variant","category","cart","shipping"):
        raise ValueError("نوع یا محدوده تخفیف نامعتبر است.")
    value=int(discount_value)
    min_order_amount = int(min_order_amount)
    min_quantity = int(min_quantity)
    max_discount = int(max_discount)
    if value<=0 or (discount_type=="percent" and value>10000):
        raise ValueError("مقدار تخفیف نامعتبر است.")
    if min_order_amount < 0 or min_quantity < 0 or max_discount < 0:
        raise ValueError("شرط حداقل یا سقف تخفیف نمی‌تواند منفی باشد.")
    with connect() as con:
        if not con.execute("SELECT 1 FROM discount_campaigns WHERE id=?",(int(campaign_id),)).fetchone(): raise ValueError("کمپین پیدا نشد.")
        cur=con.execute("""INSERT INTO discount_rules(campaign_id,title,discount_type,discount_value,scope,min_order_amount,min_quantity,max_discount,requires_code,new_customer_only,allow_stacking,status)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,'active')""",(int(campaign_id),str(title),discount_type,value,scope,int(min_order_amount),int(min_quantity),int(max_discount),int(bool(requires_code)),int(bool(new_customer_only)),int(bool(allow_stacking))))
        rule_id=int(cur.lastrowid)
        for target in targets or []:
            con.execute("INSERT OR IGNORE INTO discount_rule_targets(rule_id,target_type,target_id) VALUES(?,?,?)",(rule_id,str(target[0]),str(target[1])))
        return rule_id


def create_discount_code(campaign_id,rule_id,code,max_uses=0,max_uses_per_customer=0):
    normalized = discount_engine.normalize_code(code)
    if not re.fullmatch(r"[A-Z0-9_]{3,32}", normalized):
        raise ValueError("کد باید ۳ تا ۳۲ نویسه انگلیسی، عدد یا زیرخط باشد.")
    max_uses = int(max_uses)
    max_uses_per_customer = int(max_uses_per_customer)
    if max_uses < 0 or max_uses_per_customer < 0:
        raise ValueError("سقف استفاده کد نمی‌تواند منفی باشد.")
    with connect() as con:
        relation = con.execute(
            "SELECT 1 FROM discount_rules WHERE id=? AND campaign_id=?",
            (int(rule_id), int(campaign_id))
        ).fetchone()
        if not relation:
            raise ValueError("قانون تخفیف متعلق به این کمپین نیست.")
        con.execute("""
            INSERT INTO discount_codes(
                campaign_id,rule_id,code,normalized_code,max_uses,
                max_uses_per_customer,created_at
            ) VALUES(?,?,?,?,?,?,?)
        """, (
            int(campaign_id), int(rule_id), normalized, normalized,
            max_uses, max_uses_per_customer, now()
        ))


def update_discount_campaign(campaign_id, title, starts_at="", ends_at="", max_uses=0, max_uses_per_customer=0):
    title = str(title or "").strip()
    if not title:
        raise ValueError("نام کمپین الزامی است.")
    max_uses = int(max_uses)
    max_uses_per_customer = int(max_uses_per_customer)
    if max_uses < 0 or max_uses_per_customer < 0:
        raise ValueError("سقف استفاده نمی‌تواند منفی باشد.")
    parsed_start = datetime.fromisoformat(str(starts_at).replace("Z", "+00:00")) if starts_at else None
    parsed_end = datetime.fromisoformat(str(ends_at).replace("Z", "+00:00")) if ends_at else None
    if parsed_start and parsed_start.tzinfo is None: parsed_start = parsed_start.replace(tzinfo=timezone.utc)
    if parsed_end and parsed_end.tzinfo is None: parsed_end = parsed_end.replace(tzinfo=timezone.utc)
    if parsed_start and parsed_end and parsed_end <= parsed_start:
        raise ValueError("زمان پایان کمپین باید بعد از زمان شروع باشد.")
    with connect() as con:
        cur = con.execute("""
            UPDATE discount_campaigns
            SET title=?, starts_at=?, ends_at=?, max_uses=?, max_uses_per_customer=?, updated_at=?
            WHERE id=? AND status<>'archived'
        """, (title,str(starts_at or ""),str(ends_at or ""),max_uses,max_uses_per_customer,now(),int(campaign_id)))
        return cur.rowcount > 0


def set_discount_campaign_status(campaign_id,status):
    if status not in ("draft","scheduled","active","paused","ended","archived"): raise ValueError("وضعیت کمپین نامعتبر است.")
    with connect() as con:
        cur=con.execute("UPDATE discount_campaigns SET status=?,updated_at=? WHERE id=?",(status,now(),int(campaign_id)))
        return cur.rowcount>0


def list_discount_campaigns():
    with connect() as con:
        return [dict(r) for r in con.execute("""SELECT c.*,COUNT(DISTINCT r.id) rules_count,COUNT(DISTINCT dc.id) codes_count
            FROM discount_campaigns c LEFT JOIN discount_rules r ON r.campaign_id=c.id
            LEFT JOIN discount_codes dc ON dc.campaign_id=c.id GROUP BY c.id ORDER BY c.id DESC""").fetchall()]



def delete_discount_campaign(campaign_id):
    """Permanently remove a campaign and its operational data.

    Order rows and order_discounts snapshots are intentionally preserved so
    completed orders and their financial history remain intact.
    """
    campaign_id = int(campaign_id)
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        campaign = con.execute(
            "SELECT id, title FROM discount_campaigns WHERE id=?",
            (campaign_id,)
        ).fetchone()
        if not campaign:
            return False

        code_rows = con.execute(
            "SELECT code, normalized_code FROM discount_codes WHERE campaign_id=?",
            (campaign_id,)
        ).fetchall()
        codes = set()
        for row in code_rows:
            if row["code"]:
                codes.add(str(row["code"]))
            if row["normalized_code"]:
                codes.add(str(row["normalized_code"]))
        if codes:
            marks = ",".join("?" for _ in codes)
            con.execute(
                f"DELETE FROM cart_discount_codes WHERE code IN ({marks})",
                tuple(codes)
            )

        rules_count = int(con.execute(
            "SELECT COUNT(*) FROM discount_rules WHERE campaign_id=?",
            (campaign_id,)
        ).fetchone()[0])
        codes_count = len(code_rows)
        studio_count = int(con.execute(
            "SELECT COUNT(*) FROM campaign_studio_queue WHERE campaign_id=?",
            (campaign_id,)
        ).fetchone()[0])

        # Remove operational redemption links before deleting their referenced
        # coupon records. Historical order_discounts snapshots are retained.
        con.execute("DELETE FROM discount_redemptions WHERE campaign_id=?", (campaign_id,))
        redemption_count = con.execute(
            "DELETE FROM campaign_redemptions WHERE campaign_id=?", (campaign_id,)
        ).rowcount

        raffle_count = 0
        table_names = {
            row["name"] for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "campaign_raffles" in table_names:
            raffle_ids = [
                int(row["id"]) for row in con.execute(
                    "SELECT id FROM campaign_raffles WHERE campaign_id=?",
                    (campaign_id,)
                ).fetchall()
            ]
            if raffle_ids and "campaign_raffle_entries" in table_names:
                marks = ",".join("?" for _ in raffle_ids)
                con.execute(
                    f"DELETE FROM campaign_raffle_entries WHERE raffle_id IN ({marks})",
                    tuple(raffle_ids)
                )
            raffle_count = con.execute(
                "DELETE FROM campaign_raffles WHERE campaign_id=?",
                (campaign_id,)
            ).rowcount

        scheduled_count = 0
        if "campaign_scheduled_posts" in table_names:
            scheduled_count = con.execute(
                "DELETE FROM campaign_scheduled_posts WHERE campaign_id=?",
                (campaign_id,)
            ).rowcount

        con.execute("DELETE FROM discount_campaigns WHERE id=?", (campaign_id,))
        return {
            "id": campaign_id,
            "title": str(campaign["title"] or ""),
            "rules": rules_count,
            "codes": codes_count,
            "studio_items": studio_count,
            "redemptions": int(redemption_count),
            "raffles": int(raffle_count),
            "scheduled_posts": int(scheduled_count),
        }

def set_variant_cost_price(variant_id,cost_price,admin_id=None):
    if cost_price is not None and int(cost_price)<0: raise ValueError("قیمت خرید نمی‌تواند منفی باشد.")
    with connect() as con:
        cur=con.execute("UPDATE variants SET cost_price=? WHERE id=?",(None if cost_price is None else int(cost_price),int(variant_id)))
        if cur.rowcount:
            con.execute("INSERT INTO admin_logs(admin_id,action,details,created_at) VALUES(?,?,?,?)",(int(admin_id or 0),"variant_cost_price",f"variant_id={int(variant_id)};cost_price={cost_price}",now()))
        return cur.rowcount>0


def expire_unpaid_discount_orders(hours=24):
    """Cancel stale unpaid orders, restore stock, and release reserved quotas."""
    hours = max(1, int(hours))
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    expired = 0
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        orders = con.execute("""
            SELECT id FROM orders
            WHERE payment_status='unpaid' AND status='pending'
              AND created_at<>'' AND created_at<?
        """, (cutoff,)).fetchall()
        timestamp = now()
        for order in orders:
            order_id = int(order["id"])
            items = con.execute(
                "SELECT variant_id,quantity FROM order_items WHERE order_id=?",
                (order_id,)
            ).fetchall()
            for item in items:
                if item["variant_id"] is not None:
                    if not _change_variant_stock(con, int(item["variant_id"]), int(item["quantity"])):
                        raise RuntimeError("بازگرداندن موجودی سفارش منقضی‌شده ناموفق بود.")
            con.execute("""
                UPDATE orders SET status='cancelled',payment_status='expired',updated_at=?
                WHERE id=? AND payment_status='unpaid' AND status='pending'
            """, (timestamp, order_id))
            con.execute(
                "UPDATE discount_redemptions SET status='released',updated_at=? WHERE order_id=? AND status='reserved'",
                (timestamp, order_id)
            )
            con.execute(
                "UPDATE campaign_redemptions SET status='released',updated_at=? WHERE order_id=? AND status='reserved'",
                (timestamp, order_id)
            )
            expired += 1
    return expired


def discount_report():
    with connect() as con:
        rows = con.execute("""
            WITH usage AS (
                SELECT od.campaign_id,
                       COUNT(DISTINCT CASE WHEN o.payment_status='approved' THEN od.order_id END) AS orders_count,
                       COALESCE(SUM(CASE WHEN o.payment_status='approved' THEN od.amount ELSE 0 END),0) AS discount_amount
                FROM order_discounts od
                LEFT JOIN orders o ON o.id=od.order_id
                WHERE od.campaign_id IS NOT NULL
                GROUP BY od.campaign_id
            )
            SELECT c.id AS campaign_id,c.title,
                   COALESCE(u.orders_count,0) AS orders_count,
                   COALESCE(u.discount_amount,0) AS discount_amount
            FROM discount_campaigns c
            LEFT JOIN usage u ON u.campaign_id=c.id
            UNION ALL
            SELECT u.campaign_id,
                   'کمپین حذف‌شده #' || u.campaign_id AS title,
                   u.orders_count,u.discount_amount
            FROM usage u
            LEFT JOIN discount_campaigns c ON c.id=u.campaign_id
            WHERE c.id IS NULL
            ORDER BY discount_amount DESC,campaign_id DESC
        """).fetchall()
        return [dict(row) for row in rows]


def preview_cart_discount(user_id, shipping_cost=0):
    expire_unpaid_discount_orders()
    user_id=int(user_id)
    with connect() as con:
        items=con.execute("""
            SELECT c.variant_id,c.quantity,v.product_id,v.title AS variant_title,v.price,
                   v.cost_price,p.title AS product_title,p.category,p.min_profit_amount,p.min_margin_bps,p.active AS product_active,
                   v.active AS variant_active
            FROM carts c JOIN variants v ON v.id=c.variant_id
            JOIN products p ON p.id=v.product_id WHERE c.user_id=?
        """,(user_id,)).fetchall()
        if not items:
            return None
        return _discount_quote_in_transaction(con,user_id,items,int(shipping_cost or 0))


def remove_cart_discount_code(user_id):
    with connect() as con:
        con.execute("DELETE FROM cart_discount_codes WHERE user_id=?",(int(user_id),))


def import_variant_cost_prices(rows, admin_id=None):
    """Atomically import (variant_id, cost_price) rows copied from Excel."""
    normalized=[]
    seen=set()
    for variant_id,cost_price in rows:
        variant_id=int(variant_id)
        cost_price=int(cost_price)
        if variant_id<=0 or cost_price<0 or variant_id in seen:
            raise ValueError("شناسه تکراری یا قیمت خرید نامعتبر است.")
        seen.add(variant_id)
        normalized.append((cost_price,variant_id))
    if not normalized:
        raise ValueError("هیچ ردیفی برای ورود وجود ندارد.")
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        ids=[variant_id for _,variant_id in normalized]
        placeholders=",".join("?" for _ in ids)
        found={int(r["id"]) for r in con.execute(
            f"SELECT id FROM variants WHERE id IN ({placeholders})",ids
        ).fetchall()}
        missing=set(ids)-found
        if missing:
            raise ValueError("شناسه تنوع پیدا نشد: "+", ".join(map(str,sorted(missing))))
        con.executemany("UPDATE variants SET cost_price=? WHERE id=?",normalized)
        con.execute("INSERT INTO admin_logs(admin_id,action,details,created_at) VALUES(?,?,?,?)",
            (int(admin_id or 0),"variant_cost_price_import",f"rows={len(normalized)}",now()))
    return len(normalized)


def set_discount_settings(min_profit_amount=0, min_margin_bps=0):
    amount=int(min_profit_amount)
    margin=int(min_margin_bps)
    if amount<0 or margin<0 or margin>=10000:
        raise ValueError("کف سود نامعتبر است.")
    with connect() as con:
        con.executemany(
            "INSERT INTO discount_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            [("min_profit_amount",amount),("min_margin_bps",margin)]
        )


def get_discount_settings():
    with connect() as con:
        values={r["key"]:int(r["value"] or 0) for r in con.execute("SELECT key,value FROM discount_settings").fetchall()}
    return {"min_profit_amount":values.get("min_profit_amount",0),"min_margin_bps":values.get("min_margin_bps",0)}


def set_product_profit_floor(product_id, min_profit_amount=0, min_margin_bps=0):
    amount=int(min_profit_amount)
    margin=int(min_margin_bps)
    if amount<0 or margin<0 or margin>=10000:
        raise ValueError("کف سود محصول نامعتبر است.")
    with connect() as con:
        cur=con.execute(
            "UPDATE products SET min_profit_amount=?,min_margin_bps=?,updated_at=? WHERE id=?",
            (amount,margin,now(),int(product_id))
        )
        return cur.rowcount>0


def get_out_of_stock_variants(page=0, page_size=8):
    """Return paginated active variants whose effective sellable stock is zero."""
    page = max(0, int(page or 0))
    page_size = max(1, min(int(page_size or 8), 50))
    with connect() as con:
        rows = con.execute("""
            SELECT p.id AS product_id, p.title AS product_title,
                   v.id AS variant_id, v.title AS variant_title, v.stock
            FROM products p
            JOIN variants v ON v.product_id = p.id
            WHERE p.active = 1 AND v.active = 1
            ORDER BY p.id DESC, v.id
        """).fetchall()

        out_of_stock = []
        for row in rows:
            item = dict(row)
            effective_stock = _effective_variant_stock(
                con, item["variant_id"], item.get("stock")
            )
            if effective_stock <= 0:
                item["stock"] = 0
                out_of_stock.append(item)

        total = len(out_of_stock)
        pages = (total + page_size - 1) // page_size
        if pages:
            page = min(page, pages - 1)
        else:
            page = 0
        start = page * page_size
        return {
            "items": out_of_stock[start:start + page_size],
            "total": total,
            "page": page,
            "pages": pages,
            "page_size": page_size,
        }



def get_missing_cost_variants(page=0, page_size=8):
    """Return active variants whose effective acquisition cost is unknown."""
    page = max(0, int(page or 0))
    page_size = max(1, min(int(page_size or 8), 50))
    missing = {}
    with connect() as con:
        rows = con.execute("""
            SELECT p.id AS product_id, p.title AS product_title,
                   v.id AS variant_id, v.title AS variant_title, v.cost_price
            FROM products p JOIN variants v ON v.product_id = p.id
            WHERE p.active = 1 AND v.active = 1
            ORDER BY p.id DESC, v.id
        """).fetchall()
        for row in rows:
            item = dict(row)
            components = _bundle_components(con, item["variant_id"])
            if not components:
                if item.get("cost_price") is None:
                    item["usage_note"] = ""
                    missing[item["variant_id"]] = item
                continue
            for component in components:
                source = con.execute("""
                    SELECT cp.id AS product_id, cp.title AS product_title,
                           cv.id AS variant_id, cv.title AS variant_title, cv.cost_price
                    FROM variants cv JOIN products cp ON cp.id = cv.product_id
                    WHERE cv.id = ?
                """, (int(component["component_variant_id"]),)).fetchone()
                if not source or source["cost_price"] is not None:
                    continue
                source_item = dict(source)
                note = "جزء ست «{} / {}»".format(item["product_title"], item["variant_title"])
                existing = missing.get(source_item["variant_id"])
                if existing:
                    notes = existing.get("usage_note") or ""
                    if note not in notes:
                        existing["usage_note"] = (notes + "؛ " + note).strip("؛ ")
                else:
                    source_item["usage_note"] = note
                    missing[source_item["variant_id"]] = source_item
        ordered = sorted(
            missing.values(),
            key=lambda x: (int(x["product_id"]), int(x["variant_id"])),
            reverse=True,
        )
        total = len(ordered)
        pages = (total + page_size - 1) // page_size
        page = min(page, pages - 1) if pages else 0
        start = page * page_size
        return {
            "items": ordered[start:start + page_size],
            "total": total,
            "page": page,
            "pages": pages,
            "page_size": page_size,
        }


def get_campaign_studio_items(campaign_id):
    """Return item-level campaign offers, preserving profit floors when cost is known."""
    campaign_id = int(campaign_id)
    with connect() as con:
        campaign_row = con.execute(
            "SELECT * FROM discount_campaigns WHERE id=?", (campaign_id,)
        ).fetchone()
        if not campaign_row:
            return None
        campaign = dict(campaign_row)

        rule_rows = con.execute(
            "SELECT * FROM discount_rules WHERE campaign_id=? AND status='active' ORDER BY priority DESC,id",
            (campaign_id,)
        ).fetchall()

        rules = []
        code_by_rule = {}
        for row in rule_rows:
            rule = dict(row)
            if rule.get("scope") not in ("product", "variant", "category"):
                continue
            targets = con.execute(
                "SELECT target_type,target_id FROM discount_rule_targets WHERE rule_id=?",
                (int(rule["id"]),)
            ).fetchall()
            rule["target_ids"] = [
                str(t["target_id"]) if t["target_type"] == "category" else int(t["target_id"])
                for t in targets
            ]
            if not rule["target_ids"]:
                continue
            rule["campaign_id"] = campaign_id
            rule["title"] = campaign.get("title") or rule.get("title") or "تخفیف کمپین"
            # Scheduled campaigns can be designed before their start date.
            # Publishing is independently guarded by the campaign window below.
            rule["studio_min_order_amount"] = int(rule.get("min_order_amount") or 0)
            rule["studio_min_quantity"] = int(rule.get("min_quantity") or 0)
            rule["studio_new_customer_only"] = bool(rule.get("new_customer_only"))
            rule["starts_at"] = ""
            rule["ends_at"] = ""
            rule["min_order_amount"] = 0
            rule["min_quantity"] = 0
            rule["allow_stacking"] = bool(rule.get("allow_stacking") and campaign.get("allow_stacking"))
            rule["requires_code"] = bool(rule.get("requires_code"))
            if rule["requires_code"]:
                code_rows = con.execute(
                    "SELECT * FROM discount_codes WHERE campaign_id=? AND rule_id=? AND status='active' ORDER BY id",
                    (campaign_id, int(rule["id"]))
                ).fetchall()
                usable_codes = []
                for code_row in code_rows:
                    code_data = dict(code_row)
                    used_count = int(con.execute(
                        "SELECT COUNT(*) FROM discount_redemptions WHERE code_id=? AND status IN ('reserved','consumed')",
                        (int(code_data["id"]),)
                    ).fetchone()[0])
                    cap = int(code_data.get("max_uses") or 0)
                    if cap and used_count >= cap:
                        continue
                    usable_codes.append(code_data)
                if not usable_codes:
                    continue
                code_by_rule[int(rule["id"])] = usable_codes
            else:
                code_by_rule[int(rule["id"])] = []
            rules.append(rule)

        product_rows = con.execute("""
            SELECT p.id AS product_id,p.title AS product_title,p.category,
                   p.min_profit_amount,p.min_margin_bps,p.image_file_id,
                   v.id AS variant_id,v.title AS variant_title,v.price,v.cost_price,v.stock
            FROM products p
            JOIN variants v ON v.product_id=p.id
            WHERE p.active=1 AND v.active=1
            ORDER BY p.id DESC,v.id
        """).fetchall()

        settings = {
            r["key"]: int(r["value"] or 0)
            for r in con.execute("SELECT key,value FROM discount_settings").fetchall()
        }
        settings.setdefault("min_profit_amount", 0)
        settings.setdefault("min_margin_bps", 0)

        current = datetime.now(timezone.utc)
        items = []
        skipped_no_stock = 0
        unknown_cost_count = 0
        skipped_profit_floor = 0
        for row in product_rows:
            item = dict(row)
            product_id = int(item["product_id"])
            variant_id = int(item["variant_id"])
            matching_rules = []
            for candidate_rule in rules:
                candidate_scope = candidate_rule.get("scope")
                candidate_targets = set(candidate_rule.get("target_ids") or [])
                if (
                    candidate_scope == "product" and product_id in candidate_targets
                ) or (
                    candidate_scope == "variant" and variant_id in candidate_targets
                ) or (
                    candidate_scope == "category" and str(item.get("category") or "other") in candidate_targets
                ):
                    matching_rules.append(candidate_rule)
            if not matching_rules:
                continue

            if _effective_variant_stock(con, variant_id, item.get("stock")) <= 0:
                skipped_no_stock += 1
                continue
            cost = _discount_cost_for_variant(con, variant_id, item.get("cost_price"))
            cost_unknown = cost is None
            if cost_unknown:
                unknown_cost_count += 1

            engine_item = {
                "product_id": product_id,
                "variant_id": variant_id,
                "category": str(item.get("category") or "other"),
                "quantity": 1,
                "unit_price": int(item.get("price") or 0),
                "cost_price": cost,
                "min_profit_amount": int(item.get("min_profit_amount") or 0),
                "min_margin_bps": int(item.get("min_margin_bps") or 0),
            }

            code_options = [None]
            for rule in rules:
                for code_row in code_by_rule.get(int(rule["id"]), []):
                    code_options.append(str(code_row.get("normalized_code") or code_row.get("code") or ""))

            best_quote = None
            best_code = None
            for code in dict.fromkeys(code_options):
                candidate_rules = []
                for rule in rules:
                    if rule.get("requires_code"):
                        matching = [
                            c for c in code_by_rule.get(int(rule["id"]), [])
                            if code and str(c.get("normalized_code") or c.get("code") or "") == code
                        ]
                        if not matching:
                            continue
                        code_row = matching[0]
                        candidate = dict(rule)
                        candidate["code"] = code
                        candidate["code_starts_at"] = ""
                        candidate["code_ends_at"] = ""
                        candidate_rules.append(candidate)
                    else:
                        candidate_rules.append(dict(rule))
                quote = discount_engine.calculate(
                    [engine_item], candidate_rules, code=code,
                    customer={"has_paid_order": False}, settings=settings
                )
                if quote.get("item_discount", 0) > (best_quote or {}).get("item_discount", 0):
                    best_quote = quote
                    best_code = code

            if not best_quote or int(best_quote.get("item_discount") or 0) <= 0:
                skipped_profit_floor += 1
                continue

            applied_ids = {
                int(a["rule_id"]) for a in best_quote.get("applied", [])
                if a.get("rule_id") is not None
            }
            applied_rules = [r for r in rules if int(r["id"]) in applied_ids]
            conditions = []
            for rule in applied_rules:
                minimum = int(rule.get("studio_min_order_amount") or 0)
                quantity = int(rule.get("studio_min_quantity") or 0)
                if minimum:
                    conditions.append("حداقل مبلغ سبد: {:,} تومان".format(minimum))
                if quantity:
                    conditions.append("حداقل تعداد: {}".format(quantity))
                if rule.get("studio_new_customer_only"):
                    conditions.append("ویژه مشتریان جدید")
            old_price = int(item.get("price") or 0)
            discount_amount = int(best_quote["item_discount"])
            new_price = max(0, old_price - discount_amount)
            discount_percent = int(round(discount_amount * 100 / old_price)) if old_price else 0
            code_required = any(r.get("requires_code") for r in applied_rules)
            code_publishable = True
            if code_required and best_code:
                for rule in applied_rules:
                    if not rule.get("requires_code"):
                        continue
                    matched_code = next((
                        c for c in code_by_rule.get(int(rule["id"]), [])
                        if str(c.get("normalized_code") or c.get("code") or "") == best_code
                    ), None)
                    if not matched_code:
                        code_publishable = False
                        continue
                    code_start = str(matched_code.get("starts_at") or "")
                    code_end = str(matched_code.get("ends_at") or "")
                    try:
                        parsed_start = datetime.fromisoformat(code_start.replace("Z", "+00:00")) if code_start else None
                        parsed_end = datetime.fromisoformat(code_end.replace("Z", "+00:00")) if code_end else None
                        if parsed_start and parsed_start.tzinfo is None:
                            parsed_start = parsed_start.replace(tzinfo=timezone.utc)
                        if parsed_end and parsed_end.tzinfo is None:
                            parsed_end = parsed_end.replace(tzinfo=timezone.utc)
                        if parsed_start and current < parsed_start:
                            code_publishable = False
                        if parsed_end and current >= parsed_end:
                            code_publishable = False
                    except (TypeError, ValueError):
                        code_publishable = False

            items.append({
                "product_id": product_id,
                "product_title": str(item.get("product_title") or "محصول"),
                "variant_id": variant_id,
                "variant_title": str(item.get("variant_title") or "تنوع"),
                "category": str(item.get("category") or "other"),
                "old_price": old_price,
                "new_price": new_price,
                "discount_amount": discount_amount,
                "discount_percent": discount_percent,
                "cost_unknown": bool(cost_unknown),
                "code": best_code if code_required else "",
                "code_publishable": bool(code_publishable),
                "conditions": list(dict.fromkeys(conditions)),
                "rule_titles": [str(r.get("title") or "") for r in applied_rules],
            })

        items.sort(key=lambda x: (x["discount_amount"], x["discount_percent"]), reverse=True)

        starts_at = str(campaign.get("starts_at") or "")
        ends_at = str(campaign.get("ends_at") or "")
        in_window = True
        try:
            start_dt = datetime.fromisoformat(starts_at.replace("Z", "+00:00")) if starts_at else None
            end_dt = datetime.fromisoformat(ends_at.replace("Z", "+00:00")) if ends_at else None
            if start_dt and start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=timezone.utc)
            if end_dt and end_dt.tzinfo is None:
                end_dt = end_dt.replace(tzinfo=timezone.utc)
            if start_dt and current < start_dt:
                in_window = False
            if end_dt and current >= end_dt:
                in_window = False
        except (TypeError, ValueError):
            in_window = False

        usage = int(con.execute(
            "SELECT COUNT(*) FROM campaign_redemptions WHERE campaign_id=? AND status IN ('reserved','consumed')",
            (campaign_id,)
        ).fetchone()[0])
        max_uses = int(campaign.get("max_uses") or 0)
        capacity_ok = not max_uses or usage < max_uses
        publishable = campaign.get("status") in ("active", "scheduled") and in_window and capacity_ok

        non_product_rules = [
            str(r["scope"]) for r in rule_rows
            if str(r["scope"]) in ("cart", "shipping")
        ]
        return {
            "campaign": campaign,
            "items": items,
            "diagnostics": {
                "no_stock": skipped_no_stock,
                "unknown_cost": unknown_cost_count,
                "profit_floor": skipped_profit_floor,
            },
            "non_product_rules": non_product_rules,
            "usage": usage,
            "publishable": bool(publishable),
        }


# =========================================================
# صف دائمی محتوای استودیو کمپین
# =========================================================

def save_campaign_studio_asset(campaign_id, item, image_file_id):
    campaign_id = int(campaign_id)
    image_file_id = str(image_file_id or "").strip()
    if not image_file_id or not isinstance(item, dict):
        raise ValueError("اطلاعات تصویر یا محصول معتبر نیست.")
    product_id = int(item.get("product_id") or 0)
    variant_id = int(item.get("variant_id") or 0)
    if not product_id or not variant_id:
        raise ValueError("شناسه محصول یا تنوع معتبر نیست.")
    serialized = json.dumps(item, ensure_ascii=False, separators=(",", ":"))
    timestamp = now()
    with connect() as con:
        cursor = con.execute("""
            INSERT INTO campaign_studio_queue(
                campaign_id,product_id,variant_id,item_json,image_file_id,
                status,created_at,updated_at
            ) VALUES(?,?,?,?,?,'ready',?,?)
            ON CONFLICT(campaign_id,variant_id) DO UPDATE SET
                product_id=excluded.product_id,
                item_json=excluded.item_json,
                image_file_id=excluded.image_file_id,
                status='ready',
                published_at='',
                updated_at=excluded.updated_at
            WHERE campaign_studio_queue.status != 'published'
        """, (campaign_id,product_id,variant_id,serialized,image_file_id,timestamp,timestamp))
        return cursor.rowcount > 0


def get_campaign_studio_queue_item(queue_id, ready_only=False):
    query = "SELECT * FROM campaign_studio_queue WHERE id=?"
    params = [int(queue_id)]
    if ready_only:
        query += " AND status='ready'"
    with connect() as con:
        row = con.execute(query, params).fetchone()
        if not row:
            return None
        result = dict(row)
        try:
            result["item"] = json.loads(result.get("item_json") or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            result["item"] = {}
        return result


def set_campaign_studio_caption(queue_id, caption):
    caption = str(caption or "").strip()
    if len(caption) > 1000:
        raise ValueError("کپشن نباید بیشتر از ۱۰۰۰ نویسه باشد.")
    with connect() as con:
        cursor = con.execute(
            "UPDATE campaign_studio_queue SET custom_caption=?,updated_at=? WHERE id=? AND status='ready'",
            (caption, now(), int(queue_id))
        )
        return cursor.rowcount > 0


def get_campaign_studio_asset(campaign_id, variant_id):
    with connect() as con:
        row = con.execute(
            "SELECT * FROM campaign_studio_queue WHERE campaign_id=? AND variant_id=?",
            (int(campaign_id),int(variant_id))
        ).fetchone()
        if not row:
            return None
        result = dict(row)
        try:
            result["item"] = json.loads(result.get("item_json") or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            result["item"] = {}
        return result


def list_campaign_studio_queue(campaign_id=None, status=None, limit=50, offset=0):
    clauses, params = [], []
    if campaign_id is not None:
        clauses.append("q.campaign_id=?")
        params.append(int(campaign_id))
    if status:
        clauses.append("q.status=?")
        params.append(str(status))
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    params.extend([max(1,min(int(limit),100)),max(0,int(offset))])
    with connect() as con:
        rows = con.execute("""
            SELECT q.*, c.title AS campaign_title
            FROM campaign_studio_queue q
            JOIN discount_campaigns c ON c.id=q.campaign_id
        """ + where + " ORDER BY CASE q.status WHEN 'ready' THEN 0 ELSE 1 END,q.created_at DESC,q.id DESC LIMIT ? OFFSET ?", params).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["item"] = json.loads(item.get("item_json") or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                item["item"] = {}
            result.append(item)
        return result


def count_campaign_studio_queue(campaign_id=None, status=None):
    clauses, params = [], []
    if campaign_id is not None:
        clauses.append("campaign_id=?")
        params.append(int(campaign_id))
    if status:
        clauses.append("status=?")
        params.append(str(status))
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with connect() as con:
        return int(con.execute("SELECT COUNT(*) FROM campaign_studio_queue" + where, params).fetchone()[0])


def reset_campaign_studio_queue():
    """Delete every queue record (ready and published), without touching channel posts or products."""
    with connect() as con:
        ready = int(con.execute("SELECT COUNT(*) FROM campaign_studio_queue WHERE status='ready'").fetchone()[0])
        published = int(con.execute("SELECT COUNT(*) FROM campaign_studio_queue WHERE status='published'").fetchone()[0])
        con.execute("DELETE FROM campaign_studio_queue")
        return {"ready": ready, "published": published, "total": ready + published}


def mark_campaign_studio_asset_published(queue_id):
    with connect() as con:
        cursor = con.execute("""
            UPDATE campaign_studio_queue
            SET status='published',published_at=?,updated_at=?
            WHERE id=? AND status='ready'
        """, (now(),now(),int(queue_id)))
        return cursor.rowcount > 0
