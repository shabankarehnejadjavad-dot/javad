"""Operational helpers for campaign calendar, scheduled posts and raffles.

This module deliberately stores only campaign-specific operational data. Existing
orders, discount rules and the permanent creative queue remain untouched.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone, timedelta

import db


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_schema():
    with db.connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS campaign_raffles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            campaign_id INTEGER,
            title TEXT NOT NULL,
            prize TEXT NOT NULL,
            conditions TEXT NOT NULL DEFAULT '',
            starts_at TEXT NOT NULL DEFAULT '',
            closes_at TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open'
                CHECK(status IN ('open','drawn','closed')),
            winner_user_id INTEGER,
            winner_entry_id INTEGER,
            created_at TEXT NOT NULL,
            drawn_at TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_campaign_raffles_status
            ON campaign_raffles(status, closes_at);
        CREATE TABLE IF NOT EXISTS campaign_raffle_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            raffle_id INTEGER NOT NULL REFERENCES campaign_raffles(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL,
            display_name TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE(raffle_id, user_id)
        );
        CREATE INDEX IF NOT EXISTS idx_raffle_entries_raffle
            ON campaign_raffle_entries(raffle_id, id);
        CREATE TABLE IF NOT EXISTS campaign_scheduled_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            campaign_id INTEGER,
            text TEXT NOT NULL DEFAULT '',
            image_file_id TEXT NOT NULL DEFAULT '',
            scheduled_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled'
                CHECK(status IN ('scheduled','sending','published','failed','cancelled')),
            attempts INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            published_at TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_campaign_scheduled_due
            ON campaign_scheduled_posts(status, scheduled_at);
        """)
        raffle_columns = {
            row["name"] for row in con.execute("PRAGMA table_info(campaign_raffles)").fetchall()
        }
        if "starts_at" not in raffle_columns:
            con.execute("ALTER TABLE campaign_raffles ADD COLUMN starts_at TEXT NOT NULL DEFAULT ''")


def list_calendar_events():
    """Return existing discount campaigns in chronological order."""
    with db.connect() as con:
        rows = con.execute("""
            SELECT id, title, status, starts_at, ends_at, created_at
            FROM discount_campaigns
            ORDER BY CASE WHEN starts_at='' THEN 1 ELSE 0 END,
                     starts_at ASC, id DESC
        """).fetchall()
        return [dict(row) for row in rows]


def create_raffle(title, prize, conditions="", closes_at="", campaign_id=None, starts_at=None):
    title, prize = str(title or "").strip(), str(prize or "").strip()
    conditions, closes_at = str(conditions or "").strip(), str(closes_at or "").strip()
    iran_tz = timezone(timedelta(hours=3, minutes=30))
    if starts_at:
        try:
            parsed_start = datetime.fromisoformat(str(starts_at).replace("Z", "+00:00"))
            if parsed_start.tzinfo is None:
                raise ValueError("timezone required")
            starts_at = parsed_start.astimezone(timezone.utc).isoformat(timespec="seconds")
        except ValueError as exc:
            raise ValueError("زمان شروع معتبر نیست؛ از قالب ISO استفاده کن.") from exc
    else:
        local_midnight = datetime.now(timezone.utc).astimezone(iran_tz).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        starts_at = local_midnight.astimezone(timezone.utc).isoformat(timespec="seconds")
    if not 3 <= len(title) <= 100:
        raise ValueError("عنوان قرعه‌کشی باید بین ۳ تا ۱۰۰ نویسه باشد.")
    if not 2 <= len(prize) <= 300:
        raise ValueError("شرح جایزه باید بین ۲ تا ۳۰۰ نویسه باشد.")
    if len(conditions) > 1000:
        raise ValueError("شرایط قرعه‌کشی بیش از حد طولانی است.")
    if closes_at:
        try:
            parsed_close = datetime.fromisoformat(closes_at.replace("Z", "+00:00"))
            if parsed_close.tzinfo is None:
                raise ValueError("timezone required")
        except ValueError as exc:
            raise ValueError("زمان پایان معتبر نیست؛ از قالب ISO استفاده کن.") from exc
    with db.connect() as con:
        cur = con.execute("""
            INSERT INTO campaign_raffles(
                campaign_id,title,prize,conditions,starts_at,closes_at,status,created_at
            ) VALUES(?,?,?,?,?,?,'open',?)
        """, (int(campaign_id) if campaign_id else None, title, prize,
              conditions, starts_at, closes_at, _now()))
        return int(cur.lastrowid)


def _sync_approved_buyers(con, raffle):
    """Add each customer with an approved order in the raffle's purchase window once."""
    if not raffle or raffle["status"] == "drawn":
        return 0

    raffle_id = int(raffle["id"])
    starts_at = str(raffle["starts_at"] or raffle["created_at"] or "")
    closes_at = str(raffle["closes_at"] or "")

    if closes_at:
        try:
            parsed_close = datetime.fromisoformat(closes_at.replace("Z", "+00:00"))
            if parsed_close.tzinfo is None:
                return 0
            closes_at = parsed_close.astimezone(timezone.utc).isoformat(timespec="seconds")
        except ValueError:
            return 0

    date_filter = "AND created_at <= ?" if closes_at else ""
    params = [starts_at]
    if closes_at:
        params.append(closes_at)

    buyers = con.execute(
        """
        WITH eligible_orders AS (
            SELECT user_id, MIN(id) AS first_order_id
            FROM orders
            WHERE payment_status = 'approved'
              AND created_at >= ?
              {date_filter}
            GROUP BY user_id
        )
        SELECT eligible_orders.user_id,
               COALESCE(orders.recipient_name, '') AS display_name
        FROM eligible_orders
        JOIN orders ON orders.id = eligible_orders.first_order_id
        ORDER BY eligible_orders.first_order_id
        """.format(date_filter=date_filter),
        params
    ).fetchall()

    added = 0
    for buyer in buyers:
        cur = con.execute(
            """
            INSERT OR IGNORE INTO campaign_raffle_entries(
                raffle_id,user_id,display_name,created_at
            ) VALUES(?,?,?,?)
            """,
            (raffle_id, int(buyer["user_id"]), str(buyer["display_name"] or ""), _now())
        )
        added += max(0, cur.rowcount)
    return added


def list_raffles(open_only=False, limit=50, offset=0):
    limit, offset = max(1, min(int(limit), 100)), max(0, int(offset))
    with db.connect() as con:
        # Keep the participant list current whenever the admin or public list is opened.
        raffles_to_sync = con.execute(
            "SELECT * FROM campaign_raffles WHERE status IN ('open','closed')"
        ).fetchall()
        for raffle in raffles_to_sync:
            _sync_approved_buyers(con, raffle)

        sql = "SELECT r.*, COUNT(e.id) AS entries_count FROM campaign_raffles r LEFT JOIN campaign_raffle_entries e ON e.raffle_id=r.id"
        if open_only:
            sql += " WHERE r.status='open'"
        sql += " GROUP BY r.id ORDER BY r.id DESC LIMIT ? OFFSET ?"
        return [dict(row) for row in con.execute(sql, (limit, offset)).fetchall()]


def register_raffle_entry(raffle_id, user_id, display_name=""):
    display_name = str(display_name or "").strip()[:100]
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        raffle = con.execute(
            "SELECT id,status,closes_at FROM campaign_raffles WHERE id=?",
            (int(raffle_id),)
        ).fetchone()
        if not raffle or raffle["status"] != "open":
            return False
        closes_at = str(raffle["closes_at"] or "")
        if closes_at:
            try:
                parsed_close = datetime.fromisoformat(closes_at.replace("Z", "+00:00"))
                if parsed_close.tzinfo is None:
                    return False
                if parsed_close <= datetime.now(timezone.utc):
                    con.execute("UPDATE campaign_raffles SET status='closed' WHERE id=?", (int(raffle_id),))
                    return False
            except ValueError:
                return False
        cur = con.execute("""
            INSERT OR IGNORE INTO campaign_raffle_entries(
                raffle_id,user_id,display_name,created_at
            ) VALUES(?,?,?,?)
        """, (int(raffle_id), int(user_id), display_name, _now()))
        return cur.rowcount == 1


def draw_raffle_winner(raffle_id):
    """Atomically draw exactly one entry and persist the result."""
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        raffle = con.execute(
            "SELECT * FROM campaign_raffles WHERE id=?",
            (int(raffle_id),)
        ).fetchone()
        if not raffle:
            raise ValueError("قرعه‌کشی پیدا نشد.")
        if raffle["status"] == "drawn":
            raise ValueError("این قرعه‌کشی قبلاً انجام شده است.")
        if raffle["status"] not in ("open", "closed"):
            raise ValueError("وضعیت این قرعه‌کشی معتبر نیست.")
        if raffle["status"] == "open" and raffle["closes_at"]:
            try:
                closes_at = datetime.fromisoformat(str(raffle["closes_at"]).replace("Z", "+00:00"))
                if closes_at.tzinfo is None:
                    raise ValueError("زمان پایان قرعه‌کشی معتبر نیست.")
                if closes_at > datetime.now(timezone.utc):
                    raise ValueError("مهلت خرید هنوز تمام نشده است؛ پس از پایان ۲ دی قرعه‌کشی را اجرا کن.")
            except ValueError as exc:
                if "مهلت خرید هنوز" in str(exc):
                    raise
                raise ValueError("زمان پایان قرعه‌کشی معتبر نیست.") from exc
        _sync_approved_buyers(con, raffle)
        entries = con.execute(
            "SELECT id,user_id,display_name FROM campaign_raffle_entries WHERE raffle_id=? ORDER BY id",
            (int(raffle_id),)
        ).fetchall()
        if not entries:
            raise ValueError("شرکت‌کننده‌ای برای قرعه‌کشی ثبت نشده است.")
        winner = secrets.choice(entries)
        con.execute("""
            UPDATE campaign_raffles
            SET status='drawn',winner_user_id=?,winner_entry_id=?,drawn_at=?
            WHERE id=? AND status='open'
        """, (int(winner["user_id"]), int(winner["id"]), _now(), int(raffle_id)))
        return dict(winner)


def close_raffle(raffle_id):
    with db.connect() as con:
        cur = con.execute(
            "UPDATE campaign_raffles SET status='closed' WHERE id=? AND status='open'",
            (int(raffle_id),)
        )
        return cur.rowcount == 1


def create_scheduled_post(campaign_id, text, image_file_id, scheduled_at):
    text, image_file_id = str(text or "").strip(), str(image_file_id or "").strip()
    if not text and not image_file_id:
        raise ValueError("پست باید متن یا تصویر داشته باشد.")
    try:
        when = datetime.fromisoformat(str(scheduled_at).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("زمان انتشار معتبر نیست.") from exc
    if when.tzinfo is None:
        raise ValueError("زمان انتشار باید منطقه زمانی داشته باشد.")
    with db.connect() as con:
        cur = con.execute("""
            INSERT INTO campaign_scheduled_posts(
                campaign_id,text,image_file_id,scheduled_at,status,created_at
            ) VALUES(?,?,?,?,'scheduled',?)
        """, (int(campaign_id) if campaign_id else None, text, image_file_id,
              when.astimezone(timezone.utc).isoformat(timespec="seconds"), _now()))
        return int(cur.lastrowid)


def list_scheduled_posts(status=None, limit=50):
    limit = max(1, min(int(limit), 100))
    sql = "SELECT * FROM campaign_scheduled_posts"
    params = []
    if status:
        sql += " WHERE status=?"
        params.append(str(status))
    sql += " ORDER BY scheduled_at ASC,id ASC LIMIT ?"
    params.append(limit)
    with db.connect() as con:
        return [dict(row) for row in con.execute(sql, params).fetchall()]


def cancel_scheduled_post(post_id):
    with db.connect() as con:
        cur = con.execute("""
            UPDATE campaign_scheduled_posts
            SET status='cancelled'
            WHERE id=? AND status='scheduled'
        """, (int(post_id),))
        return cur.rowcount == 1


def claim_due_scheduled_posts(limit=10):
    """Claim due posts atomically; sender must mark success/failure afterwards."""
    now = _now()
    limit = max(1, min(int(limit), 50))
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute("""
            SELECT id FROM campaign_scheduled_posts
            WHERE status='scheduled' AND scheduled_at<=?
            ORDER BY scheduled_at,id LIMIT ?
        """, (now, limit)).fetchall()
        ids = [int(row["id"]) for row in rows]
        if not ids:
            return []
        marks = ",".join("?" for _ in ids)
        con.execute(
            f"UPDATE campaign_scheduled_posts SET status='sending',attempts=attempts+1 WHERE id IN ({marks}) AND status='scheduled'",
            ids
        )
        claimed = con.execute(
            f"SELECT * FROM campaign_scheduled_posts WHERE id IN ({marks}) AND status='sending' ORDER BY scheduled_at,id",
            ids
        ).fetchall()
        return [dict(row) for row in claimed]


def finish_scheduled_post(post_id, success, error=""):
    with db.connect() as con:
        cur = con.execute("""
            UPDATE campaign_scheduled_posts
            SET status=?,published_at=?,last_error=?
            WHERE id=? AND status='sending'
        """, ("published" if success else "failed",
              _now() if success else "", str(error or "")[:500], int(post_id)))
        return cur.rowcount == 1
