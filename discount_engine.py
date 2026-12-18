"""Central promotion engine for Gam Style.

All money values are integer Toman. Percentages use basis points.
The engine is deliberately independent from Bale UI so every entry point
(cart, checkout, admin preview and order creation) shares the same rules.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any

import db

BPS = 10_000
ACTIVE_STATES = ("active", "scheduled")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: Any) -> str:
    if value in (None, ""):
        return ""
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def normalize_code(value: Any) -> str:
    text = str(value or "").strip().upper()
    return text.translate(str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"
    )).replace(" ", "").replace("-", "")


def init_schema(con: sqlite3.Connection) -> None:
    con.executescript("""
    CREATE TABLE IF NOT EXISTS discount_campaigns (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        description TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'draft'
            CHECK(status IN ('draft','scheduled','active','paused','ended','archived')),
        starts_at TEXT,
        ends_at TEXT,
        priority INTEGER NOT NULL DEFAULT 100,
        stacking_policy TEXT NOT NULL DEFAULT 'best',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS discount_rules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        campaign_id INTEGER NOT NULL REFERENCES discount_campaigns(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        discount_type TEXT NOT NULL CHECK(discount_type IN ('percent','fixed','tier','shipping_free','shipping_fixed')),
        scope TEXT NOT NULL DEFAULT 'cart' CHECK(scope IN ('variant','product','category','cart','shipping')),
        value INTEGER NOT NULL DEFAULT 0,
        min_subtotal INTEGER NOT NULL DEFAULT 0,
        min_quantity INTEGER NOT NULL DEFAULT 0,
        max_discount INTEGER,
        max_uses INTEGER,
        per_customer_limit INTEGER,
        first_order_only INTEGER NOT NULL DEFAULT 0,
        target_ids TEXT NOT NULL DEFAULT '[]',
        target_categories TEXT NOT NULL DEFAULT '[]',
        stack_with_code INTEGER NOT NULL DEFAULT 0,
        stop_further_rules INTEGER NOT NULL DEFAULT 0,
        enabled INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS discount_rule_tiers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        rule_id INTEGER NOT NULL REFERENCES discount_rules(id) ON DELETE CASCADE,
        threshold INTEGER NOT NULL,
        value INTEGER NOT NULL,
        UNIQUE(rule_id, threshold)
    );
    CREATE TABLE IF NOT EXISTS discount_codes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        campaign_id INTEGER NOT NULL REFERENCES discount_campaigns(id) ON DELETE CASCADE,
        rule_id INTEGER REFERENCES discount_rules(id) ON DELETE SET NULL,
        code TEXT NOT NULL UNIQUE,
        max_uses INTEGER,
        per_customer_limit INTEGER,
        used_count INTEGER NOT NULL DEFAULT 0,
        enabled INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS discount_redemptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        campaign_id INTEGER NOT NULL,
        rule_id INTEGER NOT NULL,
        code_id INTEGER,
        user_id INTEGER NOT NULL,
        order_id INTEGER,
        discount_amount INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL CHECK(status IN ('reserved','consumed','released')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_discount_redemptions_user
        ON discount_redemptions(user_id, status);
    CREATE INDEX IF NOT EXISTS idx_discount_redemptions_order
        ON discount_redemptions(order_id, status);
    CREATE TABLE IF NOT EXISTS order_discounts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        campaign_id INTEGER,
        rule_id INTEGER,
        code_id INTEGER,
        label TEXT NOT NULL,
        discount_type TEXT NOT NULL,
        amount INTEGER NOT NULL,
        snapshot TEXT NOT NULL DEFAULT '{}'
    );
    CREATE TABLE IF NOT EXISTS cart_discount_state (
        user_id INTEGER PRIMARY KEY,
        code TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL
    );
    """)
    # Idempotent migrations for existing stores.
    variant_columns = {r["name"] for r in con.execute("PRAGMA table_info(variants)")}
    if "cost_price" not in variant_columns:
        con.execute("ALTER TABLE variants ADD COLUMN cost_price INTEGER")
    order_columns = {r["name"] for r in con.execute("PRAGMA table_info(orders)")}
    for name, definition in {
        "discount_total": "INTEGER NOT NULL DEFAULT 0",
        "item_discount": "INTEGER NOT NULL DEFAULT 0",
        "cart_discount": "INTEGER NOT NULL DEFAULT 0",
        "shipping_discount": "INTEGER NOT NULL DEFAULT 0",
        "discount_code": "TEXT NOT NULL DEFAULT ''",
        "discount_snapshot": "TEXT NOT NULL DEFAULT '{}'",
    }.items():
        if name not in order_columns:
            con.execute(f"ALTER TABLE orders ADD COLUMN {name} {definition}")
    item_columns = {r["name"] for r in con.execute("PRAGMA table_info(order_items)")}
    for name, definition in {
        "original_unit_price": "INTEGER NOT NULL DEFAULT 0",
        "item_discount": "INTEGER NOT NULL DEFAULT 0",
        "cart_discount": "INTEGER NOT NULL DEFAULT 0",
        "cost_price_snapshot": "INTEGER",
        "final_line_total": "INTEGER NOT NULL DEFAULT 0",
    }.items():
        if name not in item_columns:
            con.execute(f"ALTER TABLE order_items ADD COLUMN {name} {definition}")


def _setting(con: sqlite3.Connection, key: str, default: int = 0) -> int:
    row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    try:
        return int(row["value"]) if row else default
    except (TypeError, ValueError):
        return default


def create_campaign(name: str, description: str = "", starts_at: str = "",
                    ends_at: str = "", priority: int = 100) -> int:
    name = str(name).strip()
    if not name:
        raise ValueError("نام کمپین الزامی است.")
    start, end = _iso(starts_at), _iso(ends_at)
    if start and end and start >= end:
        raise ValueError("زمان پایان باید بعد از شروع باشد.")
    now = db.now()
    with db.connect() as con:
        init_schema(con)
        cur = con.execute("""INSERT INTO discount_campaigns
            (name,description,status,starts_at,ends_at,priority,created_at,updated_at)
            VALUES (?,?, 'draft',?,?,?,?,?)""",
            (name, str(description).strip(), start or None, end or None,
             int(priority), now, now))
        return int(cur.lastrowid)


def add_rule(campaign_id: int, name: str, discount_type: str, scope: str,
             value: int, min_subtotal: int = 0, min_quantity: int = 0,
             max_discount: int | None = None, target_ids: list[int] | None = None,
             target_categories: list[str] | None = None,
             stack_with_code: bool = False, first_order_only: bool = False,
             tiers: list[dict] | None = None) -> int:
    if discount_type not in {"percent", "fixed", "tier", "shipping_free", "shipping_fixed"}:
        raise ValueError("نوع تخفیف نامعتبر است.")
    if scope not in {"variant", "product", "category", "cart", "shipping"}:
        raise ValueError("محدوده تخفیف نامعتبر است.")
    value = int(value)
    if value < 0 or (discount_type == "percent" and value > BPS):
        raise ValueError("مقدار تخفیف نامعتبر است.")
    now = db.now()
    with db.connect() as con:
        init_schema(con)
        campaign = con.execute("SELECT id,status FROM discount_campaigns WHERE id=?",
                               (int(campaign_id),)).fetchone()
        if not campaign or campaign["status"] in ("archived", "ended"):
            raise ValueError("کمپین قابل ویرایش نیست.")
        cur = con.execute("""INSERT INTO discount_rules
            (campaign_id,name,discount_type,scope,value,min_subtotal,min_quantity,
             max_discount,target_ids,target_categories,stack_with_code,first_order_only,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (int(campaign_id), str(name).strip(), discount_type, scope, value,
             max(0, int(min_subtotal)), max(0, int(min_quantity)),
             None if max_discount is None else max(0, int(max_discount)),
             json.dumps(target_ids or [], separators=(",", ":")),
             json.dumps(target_categories or [], ensure_ascii=False),
             int(bool(stack_with_code)), int(bool(first_order_only)), now))
        rule_id = int(cur.lastrowid)
        for tier in tiers or []:
            threshold, amount = int(tier["threshold"]), int(tier["value"])
            if threshold < 1 or amount < 0:
                raise ValueError("پله تخفیف نامعتبر است.")
            con.execute("INSERT INTO discount_rule_tiers(rule_id,threshold,value) VALUES(?,?,?)",
                        (rule_id, threshold, amount))
        return rule_id


def create_code(campaign_id: int, rule_id: int, code: str,
                max_uses: int | None = None, per_customer_limit: int | None = 1) -> int:
    normalized = normalize_code(code)
    if not re.fullmatch(r"[A-Z0-9_]{3,32}", normalized):
        raise ValueError("کد باید ۳ تا ۳۲ نویسه انگلیسی، عدد یا زیرخط باشد.")
    with db.connect() as con:
        init_schema(con)
        rule = con.execute("SELECT campaign_id FROM discount_rules WHERE id=?",
                           (int(rule_id),)).fetchone()
        if not rule or int(rule["campaign_id"]) != int(campaign_id):
            raise ValueError("قانون متعلق به این کمپین نیست.")
        cur = con.execute("""INSERT INTO discount_codes
            (campaign_id,rule_id,code,max_uses,per_customer_limit,created_at)
            VALUES (?,?,?,?,?,?)""",
            (int(campaign_id), int(rule_id), normalized,
             None if max_uses is None else max(1, int(max_uses)),
             None if per_customer_limit is None else max(1, int(per_customer_limit)),
             db.now()))
        return int(cur.lastrowid)


def set_campaign_status(campaign_id: int, status: str) -> None:
    if status not in {"active", "paused", "archived"}:
        raise ValueError("وضعیت کمپین نامعتبر است.")
    with db.connect() as con:
        init_schema(con)
        row = con.execute("SELECT starts_at,ends_at FROM discount_campaigns WHERE id=?",
                          (int(campaign_id),)).fetchone()
        if not row:
            raise ValueError("کمپین پیدا نشد.")
        now = _now()
        if status == "active":
            start = datetime.fromisoformat(row["starts_at"]) if row["starts_at"] else None
            end = datetime.fromisoformat(row["ends_at"]) if row["ends_at"] else None
            if (start and now < start) or (end and now >= end):
                raise ValueError("کمپین خارج از بازه زمانی مجاز است.")
        con.execute("UPDATE discount_campaigns SET status=?,updated_at=? WHERE id=?",
                    (status, db.now(), int(campaign_id)))


def set_cart_code(user_id: int, code: str = "") -> None:
    normalized = normalize_code(code)
    with db.connect() as con:
        init_schema(con)
        if normalized:
            con.execute("""INSERT INTO cart_discount_state(user_id,code,updated_at)
                VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                code=excluded.code,updated_at=excluded.updated_at""",
                (int(user_id), normalized, db.now()))
        else:
            con.execute("DELETE FROM cart_discount_state WHERE user_id=?", (int(user_id),))


def _eligible_campaign(row: sqlite3.Row, now: datetime) -> bool:
    if row["status"] != "active":
        return False
    start = datetime.fromisoformat(row["starts_at"]) if row["starts_at"] else None
    end = datetime.fromisoformat(row["ends_at"]) if row["ends_at"] else None
    return not ((start and now < start) or (end and now >= end))


def _profit_cap(con: sqlite3.Connection, item: dict, qty: int, proposed: int) -> int:
    cost = item.get("cost_price")
    if cost is None:
        return 0
    cost = int(cost)
    minimum_amount = _setting(con, "discount_min_profit_amount", 0)
    minimum_margin = _setting(con, "discount_min_profit_bps", 0)
    floor = max(cost + minimum_amount,
                (cost * BPS + (BPS - minimum_margin) - 1) // (BPS - minimum_margin)
                if minimum_margin < BPS else cost + minimum_amount)
    return max(0, min(int(proposed), max(0, int(item["price"]) - floor)))


def _rule_matches(rule: sqlite3.Row, item: dict) -> bool:
    scope = rule["scope"]
    ids = json.loads(rule["target_ids"] or "[]")
    cats = json.loads(rule["target_categories"] or "[]")
    if scope == "variant":
        return not ids or int(item["variant_id"]) in ids
    if scope == "product":
        return not ids or int(item["product_id"]) in ids
    if scope == "category":
        return not cats or item.get("category") in cats
    return True


def _discount_for(rule: sqlite3.Row, subtotal: int, quantity: int) -> int:
    if subtotal < int(rule["min_subtotal"] or 0) or quantity < int(rule["min_quantity"] or 0):
        return 0
    kind, value = rule["discount_type"], int(rule["value"])
    if kind == "percent":
        amount = subtotal * value // BPS
    elif kind == "fixed":
        amount = value
    elif kind == "tier":
        return 0
    else:
        return 0
    if rule["max_discount"] is not None:
        amount = min(amount, int(rule["max_discount"]))
    return min(subtotal, max(0, amount))


def calculate(con: sqlite3.Connection, user_id: int, items: list[dict],
              shipping_cost: int = 0, code: str = "") -> dict:
    # Schema is initialized once at bot startup. Never executescript inside
    # the order transaction: sqlite executescript commits pending transactions.
    now = _now()
    normalized_code = normalize_code(code)
    enriched = [dict(x) for x in items]
    subtotal = sum(int(x["price"]) * int(x["quantity"]) for x in enriched)
    quantity = sum(int(x["quantity"]) for x in enriched)
    campaigns = con.execute("""SELECT * FROM discount_campaigns
        WHERE status='active' ORDER BY priority ASC,id ASC""").fetchall()
    rules = []
    for campaign in campaigns:
        if not _eligible_campaign(campaign, now):
            continue
        for rule in con.execute("""SELECT * FROM discount_rules
            WHERE campaign_id=? AND enabled=1 ORDER BY id""", (campaign["id"],)).fetchall():
            rules.append((campaign, rule))
    product_options = []
    for campaign, rule in rules:
        if rule["scope"] not in ("variant", "product", "category"):
            continue
        item_discounts = []
        for item in enriched:
            if not _rule_matches(rule, item):
                item_discounts.append(0)
                continue
            raw = _discount_for(rule, int(item["price"]) * int(item["quantity"]),
                                int(item["quantity"]))
            item_discounts.append(_profit_cap(con, item, int(item["quantity"]), raw))
        amount = sum(item_discounts)
        if amount:
            product_options.append((amount, campaign, rule, item_discounts))
    best_product = max(product_options, key=lambda x: (x[0], -int(x[1]["priority"]), -int(x[2]["id"])),
                       default=(0, None, None, [0] * len(enriched)))
    chosen_items = list(best_product[3])
    item_discount = sum(chosen_items)
    code_row = None
    code_campaign = code_rule = None
    if normalized_code:
        code_row = con.execute("""SELECT dc.*, c.status,c.starts_at,c.ends_at,c.priority,
            r.* FROM discount_codes dc JOIN discount_campaigns c ON c.id=dc.campaign_id
            JOIN discount_rules r ON r.id=dc.rule_id
            WHERE dc.code=? AND dc.enabled=1 AND r.enabled=1""", (normalized_code,)).fetchone()
        if code_row and _eligible_campaign(code_row, now):
            code_campaign, code_rule = code_row, code_row
            used = con.execute("""SELECT COUNT(*) n FROM discount_redemptions
                WHERE code_id=? AND status IN ('reserved','consumed')""",
                (code_row["id"],)).fetchone()["n"]
            personal = con.execute("""SELECT COUNT(*) n FROM discount_redemptions
                WHERE code_id=? AND user_id=? AND status IN ('reserved','consumed')""",
                (code_row["id"], int(user_id))).fetchone()["n"]
            if ((code_row["max_uses"] is not None and used >= code_row["max_uses"])
                or (code_row["per_customer_limit"] is not None and personal >= code_row["per_customer_limit"])):
                code_row = None
    cart_discount = 0
    if code_row:
        eligible_subtotal = max(0, subtotal - item_discount)
        cart_discount = _discount_for(code_row, eligible_subtotal, quantity)
        if not bool(code_row["stack_with_code"]):
            cart_discount = 0 if item_discount else cart_discount
        if code_row["first_order_only"]:
            previous = con.execute("""SELECT COUNT(*) n FROM orders
                WHERE user_id=? AND payment_status='approved'""", (int(user_id),)).fetchone()["n"]
            if previous:
                cart_discount = 0
    cart_discount = min(cart_discount, max(0, subtotal - item_discount))
    shipping_discount = 0
    shipping_rule = None
    for campaign, rule in rules:
        if rule["scope"] != "shipping" or subtotal < int(rule["min_subtotal"] or 0):
            continue
        amount = int(shipping_cost) if rule["discount_type"] == "shipping_free" else min(int(shipping_cost), int(rule["value"]))
        if amount > shipping_discount:
            shipping_discount, shipping_rule = amount, rule
    final_shipping = max(0, int(shipping_cost) - shipping_discount)
    payable_items = max(0, subtotal - item_discount - cart_discount)
    total_discount = item_discount + cart_discount + shipping_discount
    return {
        "base_subtotal": subtotal, "item_discount": item_discount,
        "cart_discount": cart_discount, "shipping_discount": shipping_discount,
        "discount_total": total_discount, "payable_subtotal": payable_items,
        "shipping_cost": int(shipping_cost), "final_shipping": final_shipping,
        "final_total": payable_items + final_shipping, "code": normalized_code if code_row else "",
        "items": [{"variant_id": int(x["variant_id"]), "discount": chosen_items[i],
                   "original_price": int(x["price"]), "quantity": int(x["quantity"]),
                   "cost_price": x.get("cost_price")} for i, x in enumerate(enriched)],
        "campaign_id": (int(best_product[1]["id"]) if best_product[1] else
                       (int(code_row["campaign_id"]) if code_row else None)),
        "rule_id": (int(best_product[2]["id"]) if best_product[2] else
                    (int(code_row["rule_id"]) if code_row else None)),
        "code_id": int(code_row["id"]) if code_row else None,
        "shipping_rule_id": int(shipping_rule["id"]) if shipping_rule else None,
        "explanation": []
    }


def preview(user_id: int, items: list[dict], shipping_cost: int = 0, code: str = "") -> dict:
    with db.connect() as con:
        return calculate(con, user_id, items, shipping_cost, code)


def list_campaigns() -> list[dict]:
    with db.connect() as con:
        init_schema(con)
        return [dict(r) for r in con.execute("""
            SELECT c.*,COUNT(DISTINCT r.id) rule_count,COUNT(DISTINCT d.id) code_count
            FROM discount_campaigns c
            LEFT JOIN discount_rules r ON r.campaign_id=c.id
            LEFT JOIN discount_codes d ON d.campaign_id=c.id
            GROUP BY c.id ORDER BY c.id DESC
        """).fetchall()]


def set_profit_floor(min_amount: int, min_margin_bps: int) -> None:
    if int(min_amount) < 0 or not 0 <= int(min_margin_bps) < BPS:
        raise ValueError("کف سود نامعتبر است.")
    with db.connect() as con:
        init_schema(con)
        for key, value in (("discount_min_profit_amount", min_amount),
                           ("discount_min_profit_bps", min_margin_bps)):
            con.execute("""INSERT INTO settings(key,value) VALUES(?,?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                (key, str(int(value))))


def set_cost_price(variant_id: int, cost_price: int) -> None:
    if int(cost_price) < 0:
        raise ValueError("قیمت خرید نمی‌تواند منفی باشد.")
    with db.connect() as con:
        init_schema(con)
        cur = con.execute("UPDATE variants SET cost_price=? WHERE id=?",
                          (int(cost_price), int(variant_id)))
        if cur.rowcount != 1:
            raise ValueError("تنوع محصول پیدا نشد.")


def import_cost_prices_csv(text: str) -> dict:
    import csv
    from io import StringIO
    reader = csv.DictReader(StringIO(str(text)))
    if not reader.fieldnames or not {"variant_id", "cost_price"}.issubset(set(reader.fieldnames)):
        raise ValueError("ستون‌های فایل باید variant_id و cost_price باشند.")
    rows, errors = [], []
    for line, row in enumerate(reader, 2):
        try:
            vid, cost = int(row["variant_id"]), int(row["cost_price"])
            if vid < 1 or cost < 0:
                raise ValueError()
            rows.append((vid, cost))
        except (TypeError, ValueError):
            errors.append(f"ردیف {line}: شناسه یا قیمت خرید نامعتبر است.")
    if errors:
        return {"updated": 0, "errors": errors}
    with db.connect() as con:
        init_schema(con)
        con.execute("BEGIN IMMEDIATE")
        for vid, cost in rows:
            cur = con.execute("UPDATE variants SET cost_price=? WHERE id=?", (cost, vid))
            if cur.rowcount != 1:
                raise ValueError(f"تنوع {vid} پیدا نشد؛ هیچ تغییری ثبت نشد.")
    return {"updated": len(rows), "errors": []}


def reserve_redemption(con: sqlite3.Connection, user_id: int, order_id: int,
                       result: dict) -> None:
    code_id = result.get("code_id")
    rule_id = result.get("rule_id")
    campaign_id = result.get("campaign_id")
    if not rule_id or not campaign_id:
        return
    now = db.now()
    con.execute("""INSERT INTO discount_redemptions
        (campaign_id,rule_id,code_id,user_id,order_id,discount_amount,status,created_at,updated_at)
        VALUES(?,?,?,?,?,?,'reserved',?,?)""",
        (campaign_id, rule_id, code_id, int(user_id), int(order_id),
         int(result["item_discount"] + result["cart_discount"]), now, now))
    if code_id:
        cur = con.execute("""UPDATE discount_codes SET used_count=used_count+1
            WHERE id=? AND enabled=1 AND (max_uses IS NULL OR used_count<max_uses)""",
            (int(code_id),))
        if cur.rowcount != 1:
            raise ValueError("ظرفیت کد تخفیف هم‌زمان تکمیل شد؛ دوباره تلاش کنید.")


def consume_redemption(con: sqlite3.Connection, order_id: int) -> None:
    con.execute("""UPDATE discount_redemptions SET status='consumed',updated_at=?
        WHERE order_id=? AND status='reserved'""", (db.now(), int(order_id)))


def release_redemption(con: sqlite3.Connection, order_id: int) -> None:
    rows = con.execute("""SELECT code_id FROM discount_redemptions
        WHERE order_id=? AND status='reserved'""", (int(order_id),)).fetchall()
    for row in rows:
        if row["code_id"]:
            con.execute("UPDATE discount_codes SET used_count=MAX(0,used_count-1) WHERE id=?",
                        (row["code_id"],))
    con.execute("""UPDATE discount_redemptions SET status='released',updated_at=?
        WHERE order_id=? AND status='reserved'""", (db.now(), int(order_id)))


def get_cart_code(user_id: int) -> str:
    with db.connect() as con:
        init_schema(con)
        row = con.execute("SELECT code FROM cart_discount_state WHERE user_id=?",
                          (int(user_id),)).fetchone()
        return str(row["code"]) if row else ""


def get_campaign(campaign_id: int) -> dict | None:
    with db.connect() as con:
        init_schema(con)
        row = con.execute("SELECT * FROM discount_campaigns WHERE id=?",
                          (int(campaign_id),)).fetchone()
        return dict(row) if row else None


def list_rules(campaign_id: int) -> list[dict]:
    with db.connect() as con:
        init_schema(con)
        return [dict(r) for r in con.execute(
            "SELECT * FROM discount_rules WHERE campaign_id=? ORDER BY id",
            (int(campaign_id),)).fetchall()]


def list_codes(campaign_id: int) -> list[dict]:
    with db.connect() as con:
        init_schema(con)
        return [dict(r) for r in con.execute(
            "SELECT * FROM discount_codes WHERE campaign_id=? ORDER BY id DESC",
            (int(campaign_id),)).fetchall()]
