
from pathlib import Path
import zipfile

ROOT = Path(__file__).parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)

FILES = {
    "requirements.txt": """httpx>=0.27,<1.0
python-dotenv>=1.0,<2.0
""",

    ".env.example": """BALE_BOT_TOKEN=YOUR_BOT_TOKEN
ADMIN_ID=YOUR_NUMERIC_USER_ID
STORE_TITLE=فروشگاه من
POLLING_TIMEOUT=30
""",

    "run.bat": r"""@echo off
chcp 65001 > nul
py -3 -m venv .venv
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
if not exist .env copy .env.example .env
python app.py
pause
""",

    "config.py": """import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BALE_BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
STORE_TITLE = os.getenv("STORE_TITLE", "فروشگاه من")
POLLING_TIMEOUT = int(os.getenv("POLLING_TIMEOUT", "30"))

if not BOT_TOKEN:
    raise RuntimeError("توکن ربات در فایل .env تنظیم نشده است.")
""",

    "db.py": '''import sqlite3
from pathlib import Path

DB = Path(__file__).parent / "data" / "store.db"

def connect():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS customers(
            user_id INTEGER PRIMARY KEY,
            first_name TEXT DEFAULT '',
            phone TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS products(
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS variants(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER REFERENCES products(id),
            title TEXT NOT NULL,
            price INTEGER NOT NULL,
            stock INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS carts(
            user_id INTEGER,
            variant_id INTEGER,
            quantity INTEGER NOT NULL,
            UNIQUE(user_id, variant_id)
        );

        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            total INTEGER,
            status TEXT DEFAULT 'pending'
        );
        """)

def add_product(pid, title, price, stock, variant):
    with connect() as con:
        con.execute(
            "INSERT INTO products(id,title) VALUES(?,?) "
            "ON CONFLICT(id) DO UPDATE SET title=excluded.title",
            (pid, title)
        )
        con.execute(
            "INSERT INTO variants(product_id,title,price,stock) VALUES(?,?,?,?)",
            (pid, variant, price, stock)
        )

def get_product(pid):
    with connect() as con:
        p = con.execute(
            "SELECT * FROM products WHERE id=? AND active=1", (pid,)
        ).fetchone()
        if not p:
            return None, []
        v = con.execute(
            "SELECT * FROM variants WHERE product_id=? ORDER BY id", (pid,)
        ).fetchall()
        return p, v

def add_cart(user_id, variant_id, quantity):
    with connect() as con:
        v = con.execute(
            "SELECT stock FROM variants WHERE id=?", (variant_id,)
        ).fetchone()
        if not v or quantity < 1 or quantity > 18:
            return False
        old = con.execute(
            "SELECT quantity FROM carts WHERE user_id=? AND variant_id=?",
            (user_id, variant_id)
        ).fetchone()
        new_quantity = quantity + (old["quantity"] if old else 0)
        if new_quantity > v["stock"]:
            return False
        con.execute(
            "INSERT INTO carts VALUES(?,?,?) "
            "ON CONFLICT(user_id,variant_id) DO UPDATE SET quantity=excluded.quantity",
            (user_id, variant_id, new_quantity)
        )
        return True

def cart(user_id):
    with connect() as con:
        return con.execute("""
            SELECT p.title, v.title AS variant, v.price,
                   c.quantity, v.price*c.quantity AS total
            FROM carts c
            JOIN variants v ON v.id=c.variant_id
            JOIN products p ON p.id=v.product_id
            WHERE c.user_id=?
        """, (user_id,)).fetchall()
''',

    "bale_api.py": '''import httpx

class BaleAPI:
    def __init__(self, token):
        self.base = f"https://tapi.bale.ai/bot{token}"
        self.client = httpx.Client(timeout=45)

    def call(self, method, data=None):
        r = self.client.post(
            f"{self.base}/{method}",
            json=data or {}
        )
        r.raise_for_status()
        result = r.json()
        if not result.get("ok"):
            raise RuntimeError(result)
        return result.get("result")

    def updates(self, offset=None, timeout=30):
        data = {"timeout": timeout, "limit": 100}
        if offset is not None:
            data["offset"] = offset
        return self.call("getUpdates", data)

    def send(self, chat_id, text, keyboard=None):
        data = {"chat_id": chat_id, "text": text}
        if keyboard:
            data["reply_markup"] = keyboard
        return self.call("sendMessage", data)

    def answer(self, callback_id):
        return self.call("answerCallbackQuery", {
            "callback_query_id": callback_id
        })

    def close(self):
        self.client.close()
''',

    "keyboards.py": '''def inline(rows):
    return {"inline_keyboard": rows}

def main_menu():
    return {
        "keyboard": [
            [{"text": "سبد خرید"}, {"text": "منوی اصلی"}],
            [{"text": "جستجو"}, {"text": "ثبت همکاری"}],
            [{"text": "پروفایل"}, {"text": "کیف پول"}],
            [{"text": "علاقه‌مندی‌ها"}, {"text": "سفارشات من"}]
        ],
        "resize_keyboard": True
    }

def variants(items):
    rows = []
    for item in items:
        rows.append([{
            "text": f"{item['title']} | {item['price']:,} تومان",
            "callback_data": f"variant:{item['id']}"
        }])
    return inline(rows)

def quantities(variant_id):
    rows = []
    for start in range(1, 19, 3):
        rows.append([
            {"text": str(n), "callback_data": f"qty:{variant_id}:{n}"}
            for n in range(start, min(start+3, 19))
        ])
    return inline(rows)
''',

    "app.py": '''import time
import logging

import config
import db
from bale_api import BaleAPI
from keyboards import main_menu, inline, variants, quantities

logging.basicConfig(level=logging.INFO)

api = BaleAPI(config.BOT_TOKEN)
selections = {}

def send(chat, text, keyboard=None):
    api.send(chat, text, keyboard)

def show_product(chat, pid):
    product, options = db.get_product(pid)
    if not product:
        send(chat, "محصول پیدا نشد.")
        return
    if not options:
        send(chat, product["title"] + "\\\\nتنوعی ثبت نشده است.")
        return
    send(
        chat,
        f"{product['title']}\\\\nشناسه: {pid}\\\\nیک گزینه انتخاب کنید:",
        variants(options)
    )

def show_cart(user, chat):
    items = db.cart(user)
    if not items:
        send(chat, "سبد خرید شما خالی است.")
        return
    total = sum(x["total"] for x in items)
    lines = ["سبد خرید شما:"]
    for x in items:
        lines.append(
            f"{x['title']} - {x['variant']}\\\\n"
            f"تعداد: {x['quantity']} | {x['total']:,} تومان"
        )
    lines.append(f"مبلغ کل: {total:,} تومان")
    send(chat, "\\\\n".join(lines), inline([
        [{"text": "ادامه خرید", "callback_data": "menu"}],
        [{"text": "تکمیل خرید", "callback_data": "checkout"}]
    ]))

def on_message(message):
    chat = message.get("chat", {}).get("id")
    user = message.get("from", {}).get("id")
    if not chat or not user:
        return

    text = (message.get("text") or "").strip()

    if text.startswith("/start"):
        parts = text.split(maxsplit=1)
        if len(parts) == 2 and parts[1].startswith("product_"):
            try:
                show_product(chat, int(parts[1].split("_")[1]))
            except ValueError:
                send(chat, "شناسه محصول نامعتبر است.")
        else:
            send(chat, f"به {config.STORE_TITLE} خوش آمدید.", main_menu())
        return

    if user == config.ADMIN_ID and text.startswith("/addproduct "):
        try:
            pid, title, price, stock, variant = [
                x.strip() for x in text[12:].split("|", 4)
            ]
            db.add_product(int(pid), title, int(price), int(stock), variant)
            send(chat, "محصول ثبت شد.")
        except Exception:
            send(chat, "قالب دستور اشتباه است.")
        return

    if text == "سبد خرید":
        show_cart(user, chat)
    elif text in ("منوی اصلی", "/menu"):
        send(chat, "منوی اصلی", main_menu())
    elif text == "جستجو":
        send(chat, "نام محصول را جستجو کنید. (در نسخه بعد تکمیل می‌شود)")
    elif text == "پروفایل":
        send(chat, "پروفایل در نسخه بعد تکمیل می‌شود.")
    elif text == "کیف پول":
        send(chat, "موجودی کیف پول: ۰ تومان")
    elif text == "علاقه‌مندی‌ها":
        send(chat, "لیست علاقه‌مندی‌ها خالی است.")
    elif text == "سفارشات من":
        send(chat, "هنوز سفارشی ثبت نشده است.")
    elif text == "ثبت همکاری":
        send(chat, "فرم همکاری در نسخه بعد تکمیل می‌شود.")

def on_callback(query):
    api.answer(query["id"])
    data = query.get("data", "")
    chat = query.get("message", {}).get("chat", {}).get("id")
    user = query.get("from", {}).get("id")
    if not chat or not user:
        return

    if data == "menu":
        send(chat, "منوی اصلی", main_menu())

    elif data.startswith("variant:"):
        vid = int(data.split(":")[1])
        selections[user] = {"variant": vid, "quantity": 1}
        send(chat, "چند عدد می‌خواهید؟", quantities(vid))

    elif data.startswith("qty:"):
        _, vid, qty = data.split(":")
        selections[user] = {"variant": int(vid), "quantity": int(qty)}
        send(chat, f"تعداد انتخابی: {qty}", inline([
            [{"text": "ثبت", "callback_data": f"add:{vid}"}]
        ]))

    elif data.startswith("add:"):
        vid = int(data.split(":")[1])
        selection = selections.get(user)
        if not selection or selection["variant"] != vid:
            send(chat, "انتخاب منقضی شده است.")
            return
        if db.add_cart(user, vid, selection["quantity"]):
            selections.pop(user, None)
            send(chat, "کالای انتخابی به سبد خرید اضافه شد.", inline([
                [{"text": "ادامه خرید", "callback_data": "menu"}],
                [{"text": "تکمیل خرید", "callback_data": "checkout"}]
            ]))
        else:
            send(chat, "موجودی کافی نیست.")

    elif data == "checkout":
        send(chat, "انتخاب روش ارسال:", inline([
            [{"text": "پست", "callback_data": "shipping:post"}],
            [{"text": "تیپاکس", "callback_data": "shipping:tipax"}]
        ]))

    elif data.startswith("shipping:"):
        send(chat, "اطلاعات گیرنده در نسخه بعدی تکمیل می‌شود.")

def main():
    db.init_db()
    offset = None
    logging.info("ربات اجرا شد.")
    try:
        while True:
            try:
                updates = api.updates(offset, config.POLLING_TIMEOUT) or []
                for update in updates:
                    if "message" in update:
                        on_message(update["message"])
                    elif "callback_query" in update:
                        on_callback(update["callback_query"])
                    offset = update.get("update_id", 0) + 1
            except KeyboardInterrupt:
                break
            except Exception:
                logging.exception("خطا در دریافت آپدیت")
                time.sleep(3)
    finally:
        api.close()

if __name__ == "__main__":
    main()
'''
}

for name, content in FILES.items():
    (ROOT / name).write_text(content, encoding="utf-8")

zip_path = ROOT.parent / "bale_store_bot_v1.zip"
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
    for path in ROOT.rglob("*"):
        if path.is_file():
            archive.write(path, path.relative_to(ROOT.parent))

print("پروژه و فایل ZIP ساخته شدند.")
print("مسیر پروژه:", ROOT)
print("مسیر ZIP:", zip_path)
print("فایل‌ها:", ", ".join(FILES))
