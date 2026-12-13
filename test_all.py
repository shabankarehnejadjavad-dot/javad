# -*- coding: utf-8 -*-
"""
test_all.py
یک فایل تست یکپارچه برای فروشگاه Bale.

شامل:
- تست‌های هسته دیتابیس
- تست سبد و سفارش
- تست رسید و پرداخت
- تست امنیت ورود مدیر
- تست state/settings
- تست توابع ورودی app
- تست‌های E2E سطح اپلیکیشن با Mock کردن Bale API
- تست خطاها و دسترسی‌ها

اجرا:
    python test_all.py

یا:
    python -m unittest -v test_all.py
"""

import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import db


USER_ID = 987654321
OTHER_USER_ID = 987654322


class IsolatedDBMixin:
    """هر تست روی یک کپی مستقل از دیتابیس پایه اجرا می‌شود."""

    @classmethod
    def setUpClass(cls):
        cls.original_db = db.DB
        cls.baseline_dir = Path(tempfile.mkdtemp(prefix="bale_test_baseline_"))
        cls.baseline_db = cls.baseline_dir / "baseline.db"

        # اگر دیتابیس فعلی وجود داشته باشد، از آن snapshot می‌گیریم.
        # در غیر این صورت یک DB جدید می‌سازیم.
        if Path(db.DB).exists():
            src = sqlite3.connect(db.DB)
            dst = sqlite3.connect(cls.baseline_db)
            src.backup(dst)
            dst.close()
            src.close()
        else:
            old = db.DB
            db.DB = str(cls.baseline_db)
            db.init_db()
            db.DB = old

    @classmethod
    def tearDownClass(cls):
        db.DB = cls.original_db
        shutil.rmtree(cls.baseline_dir, ignore_errors=True)

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="bale_test_case_"))
        self.test_db = self.temp_dir / "test.db"

        src = sqlite3.connect(self.baseline_db)
        dst = sqlite3.connect(self.test_db)
        src.backup(dst)
        dst.close()
        src.close()

        self._old_db = db.DB
        db.DB = str(self.test_db)
        db.init_db()

    def tearDown(self):
        db.DB = self._old_db
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def create_product(self, price=100000, stock=10, title="محصول تست"):
        return db.add_product(
            title,
            "تنوع اصلی",
            price,
            stock,
            "توضیحات تست",
        )


class DBTests(IsolatedDBMixin, unittest.TestCase):

    def test_db_integrity_and_foreign_keys(self):
        with db.connect() as conn:
            fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
            self.assertEqual(fk, 1)

            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }

        for name in {
            "products",
            "variants",
            "carts",
            "orders",
            "order_items",
            "payment_receipts",
            "admin_security",
            "admin_logs",
            "settings",
            "user_state",
        }:
            self.assertIn(name, tables)

    def test_product_crud_and_validation(self):
        product_id = self.create_product(price=250000, stock=7)
        self.assertTrue(product_id)

        product = db.get_product(product_id)
        self.assertEqual(product["title"], "محصول تست")

        variants = db.get_variants(product_id, active_only=False)
        self.assertEqual(len(variants), 1)
        variant_id = variants[0]["id"]

        self.assertTrue(
            db.update_product(
                product_id,
                title="محصول ویرایش‌شده",
                description="توضیح جدید",
            )
        )
        self.assertTrue(
            db.update_variant(
                variant_id,
                title="تنوع ویرایش‌شده",
                price=300000,
                stock=9,
            )
        )

        product = db.get_product(product_id)
        variant = db.get_variant(variant_id)

        self.assertEqual(product["title"], "محصول ویرایش‌شده")
        self.assertEqual(variant["price"], 300000)
        self.assertEqual(variant["stock"], 9)

        with self.assertRaises(Exception):
            db.add_product("", "x", 100, 1)

        with self.assertRaises(Exception):
            db.add_product("x", "y", 0, 1)

    def test_cart_accumulation_validation_and_clear(self):
        product_id = self.create_product(stock=10)
        variant_id = db.get_variants(product_id, active_only=False)[0]["id"]

        self.assertTrue(db.add_cart(USER_ID, variant_id, 2))
        self.assertTrue(db.add_cart(USER_ID, variant_id, 3))

        items = db.cart(USER_ID)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["quantity"], 5)

        with self.assertRaises(Exception):
            db.add_cart(USER_ID, variant_id, 0)

        with self.assertRaises(Exception):
            db.add_cart(USER_ID, variant_id, -1)

        db.clear_cart(USER_ID)
        self.assertEqual(db.cart(USER_ID), [])

    def test_order_totals_and_stock_reduction(self):
        product_id = self.create_product(price=120000, stock=10)
        variant_id = db.get_variants(product_id, active_only=False)[0]["id"]

        db.add_cart(USER_ID, variant_id, 3)

        order_id = db.create_order(
            USER_ID,
            {
                "shipping_method": "post",
                "recipient_name": "کاربر تست",
                "phone": "09123456789",
                "postal_code": "1234567890",
                "address": "آدرس تست برای ثبت سفارش",
                "shipping_cost": 20000,
            },
        )

        self.assertTrue(order_id)

        order = db.get_order(order_id)
        self.assertEqual(order["total"], 360000)
        self.assertEqual(order["shipping_cost"], 20000)
        self.assertEqual(order["final_total"], 380000)

        variant = db.get_variant(variant_id)
        self.assertEqual(variant["stock"], 7)
        self.assertEqual(db.cart(USER_ID), [])

        items = db.get_order_items(order_id)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["quantity"], 3)

    def test_empty_cart_order_fails(self):
        with self.assertRaises(ValueError):
            db.create_order(
                USER_ID,
                {
                    "shipping_method": "post",
                    "recipient_name": "کاربر تست",
                    "phone": "09123456789",
                    "postal_code": "1234567890",
                    "address": "آدرس تست برای ثبت سفارش",
                    "shipping_cost": 0,
                },
            )

    def test_negative_shipping_fails(self):
        product_id = self.create_product()
        variant_id = db.get_variants(product_id, active_only=False)[0]["id"]
        db.add_cart(USER_ID, variant_id, 1)

        with self.assertRaises(Exception):
            db.create_order(
                USER_ID,
                {
                    "shipping_method": "post",
                    "recipient_name": "کاربر تست",
                    "phone": "09123456789",
                    "postal_code": "1234567890",
                    "address": "آدرس تست برای ثبت سفارش",
                    "shipping_cost": -1,
                },
            )

    def test_failed_order_does_not_reduce_stock(self):
        product_id = self.create_product(stock=1)
        variant_id = db.get_variants(product_id, active_only=False)[0]["id"]

        db.add_cart(USER_ID, variant_id, 2)

        with self.assertRaises(Exception):
            db.create_order(
                USER_ID,
                {
                    "shipping_method": "post",
                    "recipient_name": "کاربر تست",
                    "phone": "09123456789",
                    "postal_code": "1234567890",
                    "address": "آدرس تست برای ثبت سفارش",
                    "shipping_cost": 0,
                },
            )

        self.assertEqual(db.get_variant(variant_id)["stock"], 1)
        self.assertEqual(db.cart(USER_ID)[0]["quantity"], 2)

    def _make_order(self, user_id=USER_ID, stock=10):
        product_id = self.create_product(price=100000, stock=stock)
        variant_id = db.get_variants(product_id, active_only=False)[0]["id"]
        db.add_cart(user_id, variant_id, 1)
        order_id = db.create_order(
            user_id,
            {
                "shipping_method": "post",
                "recipient_name": "کاربر تست",
                "phone": "09123456789",
                "postal_code": "1234567890",
                "address": "آدرس تست برای ثبت سفارش",
                "shipping_cost": 0,
            },
        )
        return order_id, variant_id

    def test_payment_receipt_empty_wrong_user_success_duplicate(self):
        order_id, _ = self._make_order()

        self.assertFalse(db.submit_receipt(order_id, USER_ID, ""))
        self.assertFalse(db.submit_receipt(order_id, OTHER_USER_ID, "file-wrong-user"))

        self.assertTrue(db.submit_receipt(order_id, USER_ID, "file-ok"))
        self.assertFalse(db.submit_receipt(order_id, USER_ID, "file-duplicate"))

        order = db.get_order(order_id)
        self.assertEqual(order["payment_status"], "review")

    def test_approve_reject_and_idempotence(self):
        order_id, variant_id = self._make_order(stock=10)

        self.assertTrue(db.submit_receipt(order_id, USER_ID, "receipt-1"))
        self.assertTrue(db.approve_order(order_id))
        self.assertFalse(db.approve_order(order_id))

        order = db.get_order(order_id)
        self.assertEqual(order["payment_status"], "approved")

        # سفارش دیگری برای تست reject و برگشت موجودی
        order2, variant2 = self._make_order(stock=10)
        before = db.get_variant(variant2)["stock"]

        self.assertTrue(db.submit_receipt(order2, USER_ID, "receipt-2"))
        self.assertTrue(db.reject_order(order2))
        self.assertFalse(db.reject_order(order2))

        after = db.get_variant(variant2)["stock"]
        self.assertEqual(after, before + 1)
        self.assertEqual(db.get_order(order2)["payment_status"], "rejected")

    def test_admin_failed_login_lock(self):
        for _ in range(2):
            result = db.failed_admin_login(USER_ID)
            self.assertFalse(result.get("locked"))

        result = db.failed_admin_login(USER_ID)
        self.assertTrue(result.get("locked"))
        self.assertGreater(result.get("locked_until", 0), 0)

        security = db.admin_security(USER_ID)
        self.assertTrue(security.get("locked"))

    def test_admin_lock_expiry(self):
        with db.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO admin_security
                (user_id, failed_attempts, locked_until, last_login_at, session_until)
                VALUES (?, ?, ?, ?, ?)
                """,
                (USER_ID, 3, 1, 0, 0),
            )

        security = db.admin_security(USER_ID)
        self.assertFalse(security.get("locked"))

    def test_admin_session_and_logout(self):
        self.assertFalse(db.admin_session_valid(USER_ID))

        db.admin_login_ok(USER_ID)
        self.assertTrue(db.admin_session_valid(USER_ID))

        db.admin_logout(USER_ID)
        self.assertFalse(db.admin_session_valid(USER_ID))

    def test_state_and_settings(self):
        db.set_state(USER_ID, "name", {"shipping": "post"})
        state = db.get_state(USER_ID)

        self.assertTrue(state)
        self.assertEqual(state["state"], "name")
        self.assertEqual(state["payload"]["shipping"], "post")

        db.clear_state(USER_ID)
        self.assertFalse(db.get_state(USER_ID))

        db.set_setting("payment_info", "شماره حساب تست")
        self.assertEqual(db.get_setting("payment_info"), "شماره حساب تست")

    def test_parse_positive_int(self):
        import app

        self.assertEqual(app.parse_positive_int("123"), 123)
        self.assertEqual(app.parse_positive_int("۱۲۳"), 123)
        self.assertEqual(app.parse_positive_int("١٢٣"), 123)

        self.assertIsNone(app.parse_positive_int("0"))
        self.assertIsNone(app.parse_positive_int("-1"))
        self.assertIsNone(app.parse_positive_int("12.5"))
        self.assertIsNone(app.parse_positive_int("abc"))

    def test_sales_report(self):
        order_id, _ = self._make_order()
        self.assertTrue(order_id)

        report = db.sales_report()
        self.assertEqual(report["orders_count"], 1)
        self.assertGreaterEqual(report["sales_total"], 0)

    def test_user_order_isolation(self):
        order_id, _ = self._make_order(USER_ID)
        self.assertTrue(order_id)

        self.assertEqual(len(db.get_user_orders(USER_ID)), 1)
        self.assertEqual(len(db.get_user_orders(OTHER_USER_ID)), 0)

    def test_product_toggle_and_variant_toggle(self):
        product_id = self.create_product()
        variant_id = db.get_variants(product_id, active_only=False)[0]["id"]

        self.assertTrue(db.toggle_product(product_id, False))
        self.assertFalse(db.get_product(product_id)["active"])

        self.assertTrue(db.toggle_product(product_id, True))
        self.assertTrue(db.get_product(product_id)["active"])

        self.assertTrue(db.toggle_variant(variant_id, False))
        self.assertFalse(db.get_variant(variant_id)["active"])

        self.assertTrue(db.toggle_variant(variant_id, True))
        self.assertTrue(db.get_variant(variant_id)["active"])


class AppInputTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        import app
        cls.app = app

    def test_normalize_digits(self):
        self.assertEqual(self.app.normalize_digits("۱۲۳۴۵۶۷۸۹۰"), "1234567890")
        self.assertEqual(self.app.normalize_digits("١٢٣٤٥٦٧٨٩٠"), "1234567890")

    def test_money(self):
        self.assertIn("100,000", self.app.money(100000))
        self.assertIn("0", self.app.money(None))

    def test_message_helpers(self):
        message = {
            "chat": {"id": 123},
            "from": {"id": 456},
        }
        self.assertEqual(self.app.get_chat(message), 123)
        self.assertEqual(self.app.get_user(message), 456)

    def test_admin_hash_roundtrip(self):
        import hashlib
        import hmac
        import secrets

        pin = "123456"
        salt = secrets.token_bytes(16)
        iterations = 100000
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            pin.encode("utf-8"),
            salt,
            iterations,
            dklen=32,
        )
        stored = (
            f"pbkdf2_sha256${iterations}$"
            f"{salt.hex()}${digest.hex()}"
        )

        self.assertTrue(self.app.verify_admin_hash(pin, stored))
        self.assertFalse(self.app.verify_admin_hash("654321", stored))

        with self.assertRaises(ValueError):
            self.app.parse_admin_hash("bad")

        self.assertTrue(hmac.compare_digest(b"a", b"a"))


class AppE2ETests(IsolatedDBMixin, unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        import app
        cls.app = app

        cls.api_patcher = patch.object(app, "api", autospec=True)
        cls.mock_api = cls.api_patcher.start()

        # send() در app فقط به api.send وابسته است.
        cls.mock_api.send.return_value = {"ok": True}
        cls.mock_api.send_photo.return_value = {"ok": True}
        cls.mock_api.answer.return_value = {"ok": True}

    @classmethod
    def tearDownClass(cls):
        try:
            cls.api_patcher.stop()
        finally:
            super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.app.api.send.reset_mock()
        self.app.api.send_photo.reset_mock()
        self.app.api.answer.reset_mock()

    def message(self, user_id=USER_ID, text="", chat_id=None):
        return {
            "chat": {"id": chat_id or user_id},
            "from": {"id": user_id},
            "text": text,
        }

    def callback(self, data, user_id=USER_ID, chat_id=None):
        return {
            "id": "callback-test",
            "from": {"id": user_id},
            "message": {
                "chat": {"id": chat_id or user_id},
            },
            "data": data,
        }

    def test_start_flow(self):
        self.app.process_message(self.message(text="/start"))

        self.assertTrue(self.app.api.send.called)
        text = self.app.api.send.call_args.args[1]
        self.assertIn("خوش", text)

    def test_cancel_clears_non_receipt_state(self):
        db.set_state(USER_ID, "name", {"shipping": "post"})

        self.app.process_message(self.message(text="/cancel"))

        self.assertFalse(db.get_state(USER_ID))
        text = self.app.api.send.call_args.args[1]
        self.assertIn("لغو", text)

    def test_cancel_does_not_clear_receipt_state(self):
        db.set_state(USER_ID, "receipt", {"order_id": 99})

        self.app.process_message(self.message(text="/cancel"))

        state = db.get_state(USER_ID)
        self.assertEqual(state["state"], "receipt")
        text = self.app.api.send.call_args.args[1]
        self.assertIn("رسید", text)

    def test_non_admin_cannot_open_admin(self):
        self.app.process_message(self.message(user_id=OTHER_USER_ID, text="/admin"))

        text = self.app.api.send.call_args.args[1]
        self.assertIn("اجازه", text)

    def test_customer_name_validation(self):
        db.set_state(USER_ID, "name", {"shipping": "post"})

        self.app.process_message(self.message(text="علی"))

        self.assertEqual(db.get_state(USER_ID)["state"], "name")

        self.app.process_message(self.message(text="علی رضایی"))

        self.assertEqual(db.get_state(USER_ID)["state"], "phone")

    def test_customer_phone_validation(self):
        db.set_state(USER_ID, "phone", {
            "shipping": "post",
            "name": "علی رضایی",
        })

        self.app.process_message(self.message(text="123"))

        self.assertEqual(db.get_state(USER_ID)["state"], "phone")

        self.app.process_message(self.message(text="۰۹۱۲۳۴۵۶۷۸۹"))

        self.assertEqual(db.get_state(USER_ID)["state"], "postal")

    def test_customer_postal_validation(self):
        db.set_state(USER_ID, "postal", {
            "shipping": "post",
            "name": "علی رضایی",
            "phone": "09123456789",
        })

        self.app.process_message(self.message(text="123"))

        self.assertEqual(db.get_state(USER_ID)["state"], "postal")

        self.app.process_message(self.message(text="۱۲۳۴۵۶۷۸۹۰"))

        self.assertEqual(db.get_state(USER_ID)["state"], "address")

    def test_customer_checkout_creates_order_and_receipt_state(self):
        product_id = self.create_product(price=100000, stock=5)
        variant_id = db.get_variants(product_id, active_only=False)[0]["id"]
        db.add_cart(USER_ID, variant_id, 1)

        db.set_state(USER_ID, "name", {"shipping": "post"})

        self.app.process_message(self.message(text="علی رضایی"))
        self.app.process_message(self.message(text="۰۹۱۲۳۴۵۶۷۸۹"))
        self.app.process_message(self.message(text="۱۲۳۴۵۶۷۸۹۰"))
        self.app.process_message(self.message(text="آدرس کامل تست برای تحویل سفارش"))

        state = db.get_state(USER_ID)
        self.assertEqual(state["state"], "receipt")
        self.assertTrue(state["payload"]["order_id"])

        orders = db.get_user_orders(USER_ID)
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]["payment_status"], "unpaid")

    def test_receipt_requires_photo(self):
        order_id, _ = self._make_order()
        db.set_state(USER_ID, "receipt", {"order_id": order_id})

        self.app.process_message(self.message(text="این متن رسید است"))

        self.assertEqual(db.get_state(USER_ID)["state"], "receipt")

    def test_receipt_photo_saved_and_state_cleared(self):
        order_id, _ = self._make_order()
        db.set_state(USER_ID, "receipt", {"order_id": order_id})

        photo_message = {
            "chat": {"id": USER_ID},
            "from": {"id": USER_ID},
            "photo": [{"file_id": "small"}, {"file_id": "receipt-file"}],
        }

        self.app.process_photo(USER_ID, USER_ID, photo_message)

        order = db.get_order(order_id)
        self.assertEqual(order["payment_status"], "review")
        self.assertFalse(db.get_state(USER_ID))

        self.app.api.send_photo.assert_called_once()

    def test_wrong_user_cannot_submit_receipt(self):
        order_id, _ = self._make_order(USER_ID)
        db.set_state(OTHER_USER_ID, "receipt", {"order_id": order_id})

        photo_message = {
            "chat": {"id": OTHER_USER_ID},
            "from": {"id": OTHER_USER_ID},
            "photo": [{"file_id": "receipt-file"}],
        }

        self.app.process_photo(OTHER_USER_ID, OTHER_USER_ID, photo_message)

        self.assertNotEqual(db.get_order(order_id)["payment_status"], "review")
        self.assertFalse(db.get_state(OTHER_USER_ID))

    def test_variant_callback_rejects_invalid_quantity(self):
        product_id = self.create_product()
        variant_id = db.get_variants(product_id, active_only=False)[0]["id"]

        self.app.process_callback(
            self.callback(f"qty:{variant_id}:10")
        )

        text = self.app.api.send.call_args.args[1]
        self.assertIn("نامعتبر", text)

    def test_variant_callback_accepts_valid_quantity(self):
        product_id = self.create_product()
        variant_id = db.get_variants(product_id, active_only=False)[0]["id"]

        self.app.process_callback(
            self.callback(f"qty:{variant_id}:2")
        )

        items = db.cart(USER_ID)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["quantity"], 2)

    def test_invalid_product_callback_does_not_crash(self):
        self.app.process_callback(self.callback("product:not-a-number"))
        text = self.app.api.send.call_args.args[1]
        self.assertIn("نامعتبر", text)

    def test_menu_callback(self):
        self.app.process_callback(self.callback("menu"))
        text = self.app.api.send.call_args.args[1]
        self.assertIn("منوی اصلی", text)

    def test_receipt_photo_notification_failure_does_not_lose_receipt(self):
        order_id, _ = self._make_order()
        db.set_state(USER_ID, "receipt", {"order_id": order_id})

        self.app.api.send_photo.side_effect = RuntimeError("network down")

        photo_message = {
            "chat": {"id": USER_ID},
            "from": {"id": USER_ID},
            "photo": [{"file_id": "receipt-file"}],
        }

        self.app.process_photo(USER_ID, USER_ID, photo_message)

        self.assertEqual(db.get_order(order_id)["payment_status"], "review")
        self.assertFalse(db.get_state(USER_ID))

    def test_admin_login_wrong_pin_then_lock(self):
        import config

        old_admin_id = config.ADMIN_ID
        old_hash = config.ADMIN_PASSWORD_HASH

        try:
            config.ADMIN_ID = USER_ID

            import hashlib
            import secrets

            pin = "123456"
            salt = secrets.token_bytes(16)
            digest = hashlib.pbkdf2_hmac(
                "sha256",
                pin.encode(),
                salt,
                100000,
                dklen=32,
            )
            config.ADMIN_PASSWORD_HASH = (
                f"pbkdf2_sha256$100000${salt.hex()}${digest.hex()}"
            )

            self.app.process_message(self.message(text="/admin"))
            self.assertEqual(db.get_state(USER_ID)["state"], "admin_pin")

            self.app.process_message(self.message(text="000000"))
            self.app.process_message(self.message(text="000000"))
            self.app.process_message(self.message(text="000000"))

            self.assertFalse(db.get_state(USER_ID))
            self.assertTrue(db.admin_security(USER_ID).get("locked"))

        finally:
            config.ADMIN_ID = old_admin_id
            config.ADMIN_PASSWORD_HASH = old_hash


class ErrorAndSecurityTests(IsolatedDBMixin, unittest.TestCase):

    def test_admin_required_rejects_non_admin_and_missing_session(self):
        import app
        import config

        old_admin_id = config.ADMIN_ID
        try:
            config.ADMIN_ID = USER_ID
            self.assertFalse(app.admin_required(OTHER_USER_ID))
            self.assertFalse(app.admin_required(USER_ID))

            db.admin_login_ok(USER_ID)
            self.assertTrue(app.admin_required(USER_ID))
        finally:
            config.ADMIN_ID = old_admin_id

    def test_receipt_cannot_be_submitted_twice(self):
        product_id = self.create_product()
        variant_id = db.get_variants(product_id, active_only=False)[0]["id"]

        db.add_cart(USER_ID, variant_id, 1)
        order_id = db.create_order(
            USER_ID,
            {
                "shipping_method": "post",
                "recipient_name": "کاربر تست",
                "phone": "09123456789",
                "postal_code": "1234567890",
                "address": "آدرس تست برای ثبت سفارش",
                "shipping_cost": 0,
            },
        )

        self.assertTrue(db.submit_receipt(order_id, USER_ID, "r1"))
        self.assertFalse(db.submit_receipt(order_id, USER_ID, "r2"))

    def test_foreign_key_integrity_after_order(self):
        product_id = self.create_product()
        variant_id = db.get_variants(product_id, active_only=False)[0]["id"]

        db.add_cart(USER_ID, variant_id, 1)
        order_id = db.create_order(
            USER_ID,
            {
                "shipping_method": "post",
                "recipient_name": "کاربر تست",
                "phone": "09123456789",
                "postal_code": "1234567890",
                "address": "آدرس تست برای ثبت سفارش",
                "shipping_cost": 0,
            },
        )

        with db.connect() as conn:
            result = conn.execute("PRAGMA foreign_key_check").fetchall()

        self.assertEqual(result, [])
        self.assertTrue(db.get_order_items(order_id))


def load_tests(loader, tests, pattern):
    return unittest.defaultTestLoader.loadTestsFromModule(__import__(__name__))


if __name__ == "__main__":
    unittest.main(verbosity=2)
