"""SQLite persistence for the Stars channel access bot."""
from __future__ import annotations

import gzip
import json
import os
import sqlite3
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .i18n import DEFAULT_LANG, LANGUAGES, normalize_lang
from .rich import VALID_MEDIA_TYPES, clean_emoji_id, clean_style

MAX_TITLE = 80
MAX_DESCRIPTION = 3000
MAX_SCREEN_TEXT = 3800
MAX_TARIFFS = 12
MIN_DAYS, MAX_DAYS = 1, 3650
MIN_STARS, MAX_STARS = 1, 10_000
REMINDER_WINDOW = 24 * 60 * 60

_UNSET = object()


@dataclass(frozen=True, slots=True)
class Channel:
    chat_id: int
    title: str
    description: str
    prices: dict[int, int]
    enabled: bool
    sort_order: int = 0
    icon_emoji_id: str | None = None
    button_style: str | None = None


@dataclass(frozen=True, slots=True)
class ChannelLocale:
    chat_id: int
    lang: str
    title: str | None
    description: str | None
    media_type: str | None
    media_file_id: str | None


@dataclass(frozen=True, slots=True)
class Bundle:
    id: int
    title: str
    description: str
    prices: dict[int, int]
    channel_ids: tuple[int, ...]
    enabled: bool
    sort_order: int = 0
    icon_emoji_id: str | None = None
    button_style: str | None = None


@dataclass(frozen=True, slots=True)
class BundleLocale:
    bundle_id: int
    lang: str
    title: str | None
    description: str | None
    media_type: str | None
    media_file_id: str | None


@dataclass(frozen=True, slots=True)
class ScreenConfig:
    screen_key: str
    lang: str
    text: str | None
    media_type: str | None
    media_file_id: str | None


@dataclass(frozen=True, slots=True)
class ButtonConfig:
    button_key: str
    lang: str
    text: str | None
    emoji_id: str | None
    style: str | None


@dataclass(frozen=True, slots=True)
class ScreenLink:
    id: int
    screen_key: str
    lang: str
    text: str
    url: str
    emoji_id: str | None
    style: str | None
    sort_order: int


@dataclass(frozen=True, slots=True)
class UserProfile:
    user_id: int
    username: str | None
    first_name: str | None
    language_code: str | None
    lang: str
    lang_manual: bool
    created_at: int
    last_seen: int
    utm_source: str | None
    referrer_id: int | None
    active_promo: str | None
    is_blocked: bool


@dataclass(frozen=True, slots=True)
class Subscription:
    user_id: int
    chat_id: int
    expires_at: int
    source: str = "payment"


@dataclass(frozen=True, slots=True)
class PromoCode:
    code: str
    kind: str  # percent | stars | trial
    value: int
    max_uses: int | None
    used_count: int
    expires_at: int | None
    target_type: str | None  # channel | bundle | None
    target_id: int | None
    enabled: bool
    created_at: int
    is_system: bool = False


@dataclass(frozen=True, slots=True)
class PaymentRecord:
    telegram_charge_id: str
    user_id: int
    chat_id: int
    bundle_id: int | None
    days: int
    stars: int
    discount_stars: int
    promo_code: str | None
    is_renewal: bool
    paid_at: int
    expires_at: int
    refunded_at: int | None
    utm_source: str | None
    lang: str | None


class Store:
    """Thread-safe SQLite persistence with non-destructive migrations."""

    def __init__(self, path: str | Path = "data/bot.sqlite3") -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.execute("PRAGMA busy_timeout = 5000")
        if self.path != ":memory:":
            self._connection.execute("PRAGMA journal_mode = WAL")
        self._migrate()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        """Execute a truly atomic SQLite transaction (works with isolation_level=None)."""
        with self._lock:
            nested = self._connection.in_transaction
            if not nested:
                self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield self._connection
            except BaseException:
                if not nested and self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise
            else:
                if not nested and self._connection.in_transaction:
                    self._connection.execute("COMMIT")

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def _columns(self, table: str) -> set[str]:
        rows = self._connection.execute(f"PRAGMA table_info({table})").fetchall()
        return {str(row["name"]) for row in rows}

    def _ensure_column(self, table: str, name: str, ddl: str) -> None:
        if name not in self._columns(table):
            self._connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")

    def _migrate(self) -> None:
        with self._lock, self._connection:
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS channels (
                    chat_id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    prices_json TEXT NOT NULL DEFAULT '{}',
                    enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0, 1)),
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    last_seen INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS subscriptions (
                    user_id INTEGER NOT NULL,
                    chat_id INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    reminded_for INTEGER,
                    PRIMARY KEY (user_id, chat_id),
                    FOREIGN KEY (chat_id) REFERENCES channels(chat_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS subscriptions_expiry ON subscriptions(expires_at);
                CREATE TABLE IF NOT EXISTS payments (
                    telegram_charge_id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    chat_id INTEGER NOT NULL,
                    days INTEGER NOT NULL,
                    stars INTEGER NOT NULL,
                    paid_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS payments_user ON payments(user_id);
                CREATE TABLE IF NOT EXISTS orders (
                    payload TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    chat_id INTEGER NOT NULL,
                    days INTEGER NOT NULL,
                    stars INTEGER NOT NULL,
                    created_at INTEGER NOT NULL
                );
                """
            )

            # Non-destructive column additions on existing tables
            self._ensure_column("channels", "sort_order", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column("channels", "icon_emoji_id", "TEXT")
            self._ensure_column("channels", "button_style", "TEXT")

            self._ensure_column("users", "language_code", "TEXT")
            self._ensure_column("users", "lang", f"TEXT NOT NULL DEFAULT '{DEFAULT_LANG}'")
            self._ensure_column("users", "lang_manual", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column("users", "created_at", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column("users", "utm_source", "TEXT")
            self._ensure_column("users", "referrer_id", "INTEGER")
            self._ensure_column("users", "active_promo", "TEXT")
            self._ensure_column("users", "is_blocked", "INTEGER NOT NULL DEFAULT 0")
            self._connection.execute("UPDATE users SET created_at = last_seen WHERE created_at = 0")

            self._ensure_column("subscriptions", "source", "TEXT NOT NULL DEFAULT 'payment'")

            self._ensure_column("payments", "bundle_id", "INTEGER")
            self._ensure_column("payments", "promo_code", "TEXT")
            self._ensure_column("payments", "discount_stars", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column("payments", "is_renewal", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column("payments", "refunded_at", "INTEGER")
            self._ensure_column("payments", "utm_source", "TEXT")
            self._ensure_column("payments", "lang", "TEXT")

            self._ensure_column("orders", "bundle_id", "INTEGER")
            self._ensure_column("orders", "promo_code", "TEXT")
            self._ensure_column("orders", "discount_stars", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column("orders", "status", "TEXT NOT NULL DEFAULT 'pending'")

            # New feature tables
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS channel_i18n (
                    chat_id INTEGER NOT NULL,
                    lang TEXT NOT NULL,
                    title TEXT,
                    description TEXT,
                    media_type TEXT,
                    media_file_id TEXT,
                    PRIMARY KEY (chat_id, lang),
                    FOREIGN KEY (chat_id) REFERENCES channels(chat_id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS bundles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    prices_json TEXT NOT NULL DEFAULT '{}',
                    enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0, 1)),
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    icon_emoji_id TEXT,
                    button_style TEXT,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS bundle_channels (
                    bundle_id INTEGER NOT NULL,
                    chat_id INTEGER NOT NULL,
                    PRIMARY KEY (bundle_id, chat_id),
                    FOREIGN KEY (bundle_id) REFERENCES bundles(id) ON DELETE CASCADE,
                    FOREIGN KEY (chat_id) REFERENCES channels(chat_id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS bundle_i18n (
                    bundle_id INTEGER NOT NULL,
                    lang TEXT NOT NULL,
                    title TEXT,
                    description TEXT,
                    media_type TEXT,
                    media_file_id TEXT,
                    PRIMARY KEY (bundle_id, lang),
                    FOREIGN KEY (bundle_id) REFERENCES bundles(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS screens (
                    screen_key TEXT NOT NULL,
                    lang TEXT NOT NULL,
                    text TEXT,
                    media_type TEXT,
                    media_file_id TEXT,
                    updated_at INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (screen_key, lang)
                );
                CREATE TABLE IF NOT EXISTS buttons (
                    button_key TEXT NOT NULL,
                    lang TEXT NOT NULL,
                    text TEXT,
                    emoji_id TEXT,
                    style TEXT,
                    PRIMARY KEY (button_key, lang)
                );
                CREATE TABLE IF NOT EXISTS screen_links (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    screen_key TEXT NOT NULL,
                    lang TEXT NOT NULL,
                    text TEXT NOT NULL,
                    url TEXT NOT NULL,
                    emoji_id TEXT,
                    style TEXT,
                    sort_order INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS screen_links_lookup ON screen_links(screen_key, lang);
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    event TEXT NOT NULL,
                    target_id INTEGER,
                    meta TEXT,
                    created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS events_time ON events(created_at);
                CREATE INDEX IF NOT EXISTS events_type_time ON events(event, created_at);
                CREATE INDEX IF NOT EXISTS events_user ON events(user_id);
                CREATE INDEX IF NOT EXISTS payments_paid_at ON payments(paid_at);
                CREATE TABLE IF NOT EXISTS promocodes (
                    code TEXT PRIMARY KEY,
                    kind TEXT NOT NULL CHECK(kind IN ('percent', 'stars', 'trial')),
                    value INTEGER NOT NULL,
                    max_uses INTEGER,
                    used_count INTEGER NOT NULL DEFAULT 0,
                    expires_at INTEGER,
                    target_type TEXT,
                    target_id INTEGER,
                    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1)),
                    created_at INTEGER NOT NULL,
                    is_system INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS promo_redemptions (
                    code TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    redeemed_at INTEGER NOT NULL,
                    order_payload TEXT,
                    PRIMARY KEY (code, user_id)
                );
                CREATE TABLE IF NOT EXISTS referrals (
                    invitee_id INTEGER PRIMARY KEY,
                    referrer_id INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    rewarded_at INTEGER,
                    reward_days INTEGER NOT NULL DEFAULT 0,
                    reward_type TEXT
                );
                CREATE INDEX IF NOT EXISTS referrals_referrer ON referrals(referrer_id);
                CREATE TABLE IF NOT EXISTS broadcasts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    segment TEXT NOT NULL,
                    segment_arg TEXT,
                    text TEXT,
                    media_type TEXT,
                    media_file_id TEXT,
                    buttons_json TEXT,
                    total INTEGER NOT NULL DEFAULT 0,
                    sent INTEGER NOT NULL DEFAULT 0,
                    failed INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    finished_at INTEGER
                );
                CREATE TABLE IF NOT EXISTS user_nudges (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    target_key TEXT NOT NULL,
                    promo_code TEXT,
                    sent_at INTEGER NOT NULL,
                    UNIQUE(user_id, kind, target_key)
                );
                CREATE INDEX IF NOT EXISTS user_nudges_user_kind ON user_nudges(user_id, kind, sent_at);
                """
            )

            # Ensure is_system column exists on pre-existing promocodes tables
            self._ensure_column("promocodes", "is_system", "INTEGER NOT NULL DEFAULT 0")

            # Seed default settings without overwriting existing values
            defaults = {
                "default_lang": DEFAULT_LANG,
                "notify_purchase": "1",
                "notify_new_user": "0",
                "notify_refund": "1",
                "notify_expired_user": "1",
                "ref_enabled": "1",
                "ref_reward_days": "7",
                "ref_discount_percent": "10",
                "ref_target_channel_id": "0",
                "stars_usd_rate": "0.013",
                "nudge_checkout_enabled": "1",
                "nudge_checkout_delay_min": "120",
                "nudge_checkout_discount": "0",
                "nudge_winback_enabled": "1",
                "nudge_winback_days": "3",
                "nudge_winback_discount": "10",
                "backup_enabled": "1",
                "backup_interval_hours": "24",
                "backup_last_at": "0",
                "backup_keep_local": "7",
            }
            for key, value in defaults.items():
                self._connection.execute(
                    "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value)
                )

            # Migrate legacy catalog banner to screens['catalog'] if not already set
            legacy_banner = self._connection.execute(
                "SELECT value FROM settings WHERE key = 'banner'"
            ).fetchone()
            if legacy_banner and legacy_banner["value"]:
                has_catalog_media = self._connection.execute(
                    "SELECT 1 FROM screens WHERE screen_key = 'catalog' AND media_file_id IS NOT NULL LIMIT 1"
                ).fetchone()
                if not has_catalog_media:
                    now = int(time.time())
                    for lang in LANGUAGES:
                        self._connection.execute(
                            """
                            INSERT INTO screens(screen_key, lang, text, media_type, media_file_id, updated_at)
                            VALUES ('catalog', ?, NULL, 'photo', ?, ?)
                            ON CONFLICT(screen_key, lang) DO UPDATE SET
                                media_type = COALESCE(screens.media_type, excluded.media_type),
                                media_file_id = COALESCE(screens.media_file_id, excluded.media_file_id)
                            """,
                            (lang, str(legacy_banner["value"]), now),
                        )

    # ------------------------------------------------------------------
    # Validation helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _clean_title(value: str) -> str:
        value = " ".join(str(value).split()).strip()
        if not 1 <= len(value) <= MAX_TITLE:
            raise ValueError(f"Название должно быть длиной от 1 до {MAX_TITLE} символов")
        return value

    @staticmethod
    def _clean_description(value: str) -> str:
        value = str(value or "").strip()
        if len(value) > MAX_DESCRIPTION:
            raise ValueError(f"Описание не должно быть длиннее {MAX_DESCRIPTION} символов")
        return value

    @staticmethod
    def _clean_prices(prices: dict[int, int]) -> dict[int, int]:
        if not isinstance(prices, dict) or len(prices) > MAX_TARIFFS:
            raise ValueError(f"Нужно указать от 1 до {MAX_TARIFFS} тарифов")
        clean: dict[int, int] = {}
        for raw_days, raw_stars in prices.items():
            try:
                days, stars = int(raw_days), int(raw_stars)
            except (TypeError, ValueError) as exc:
                raise ValueError("Срок и цена должны быть целыми числами") from exc
            if not MIN_DAYS <= days <= MAX_DAYS:
                raise ValueError(f"Срок должен быть от {MIN_DAYS} до {MAX_DAYS} дней")
            if not MIN_STARS <= stars <= MAX_STARS:
                raise ValueError(f"Цена должна быть от {MIN_STARS} до {MAX_STARS} ⭐")
            if days in clean:
                raise ValueError("Сроки тарифов не должны повторяться")
            clean[days] = stars
        if not clean:
            raise ValueError("Добавь хотя бы один тариф")
        return dict(sorted(clean.items()))

    @staticmethod
    def _clean_lang(lang: str) -> str:
        if lang not in LANGUAGES:
            raise ValueError(f"Неподдерживаемый язык: {lang}")
        return lang

    # ------------------------------------------------------------------
    # Row mappers
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_channel(row: sqlite3.Row | None) -> Channel | None:
        if row is None:
            return None
        raw = json.loads(row["prices_json"])
        return Channel(
            chat_id=int(row["chat_id"]),
            title=str(row["title"]),
            description=str(row["description"]),
            prices={int(k): int(v) for k, v in raw.items()},
            enabled=bool(row["enabled"]),
            sort_order=int(row["sort_order"]),
            icon_emoji_id=row["icon_emoji_id"],
            button_style=row["button_style"],
        )

    @staticmethod
    def _row_to_subscription(row: sqlite3.Row | None) -> Subscription | None:
        if row is None:
            return None
        return Subscription(
            user_id=int(row["user_id"]),
            chat_id=int(row["chat_id"]),
            expires_at=int(row["expires_at"]),
            source=str(row["source"] or "payment"),
        )

    @staticmethod
    def _row_to_user(row: sqlite3.Row | None) -> UserProfile | None:
        if row is None:
            return None
        return UserProfile(
            user_id=int(row["user_id"]),
            username=row["username"],
            first_name=row["first_name"],
            language_code=row["language_code"],
            lang=str(row["lang"] or DEFAULT_LANG),
            lang_manual=bool(row["lang_manual"]),
            created_at=int(row["created_at"] or row["last_seen"]),
            last_seen=int(row["last_seen"]),
            utm_source=row["utm_source"],
            referrer_id=int(row["referrer_id"]) if row["referrer_id"] is not None else None,
            active_promo=row["active_promo"],
            is_blocked=bool(row["is_blocked"]),
        )

    @staticmethod
    def _row_to_promo(row: sqlite3.Row | None) -> PromoCode | None:
        if row is None:
            return None
        return PromoCode(
            code=str(row["code"]),
            kind=str(row["kind"]),
            value=int(row["value"]),
            max_uses=int(row["max_uses"]) if row["max_uses"] is not None else None,
            used_count=int(row["used_count"]),
            expires_at=int(row["expires_at"]) if row["expires_at"] is not None else None,
            target_type=row["target_type"],
            target_id=int(row["target_id"]) if row["target_id"] is not None else None,
            enabled=bool(row["enabled"]),
            created_at=int(row["created_at"]),
            is_system=bool(row["is_system"]) if "is_system" in tuple(row.keys()) else False,
        )

    @staticmethod
    def _row_to_payment(row: sqlite3.Row | None) -> PaymentRecord | None:
        if row is None:
            return None
        return PaymentRecord(
            telegram_charge_id=str(row["telegram_charge_id"]),
            user_id=int(row["user_id"]),
            chat_id=int(row["chat_id"]),
            bundle_id=int(row["bundle_id"]) if row["bundle_id"] is not None else None,
            days=int(row["days"]),
            stars=int(row["stars"]),
            discount_stars=int(row["discount_stars"] or 0),
            promo_code=row["promo_code"],
            is_renewal=bool(row["is_renewal"]),
            paid_at=int(row["paid_at"]),
            expires_at=int(row["expires_at"]),
            refunded_at=int(row["refunded_at"]) if row["refunded_at"] is not None else None,
            utm_source=row["utm_source"],
            lang=row["lang"],
        )

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            row = self._connection.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if row is None or row["value"] is None:
            return default
        return str(row["value"])

    def set_setting(self, key: str, value: str | None) -> None:
        with self._lock, self._connection:
            if value is None:
                self._connection.execute("DELETE FROM settings WHERE key = ?", (key,))
            else:
                self._connection.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, str(value)),
                )

    def get_bool_setting(self, key: str, default: bool = False) -> bool:
        raw = self.get_setting(key)
        if raw is None:
            return default
        return raw.strip().lower() in {"1", "true", "yes", "on"}

    def get_int_setting(self, key: str, default: int = 0) -> int:
        raw = self.get_setting(key)
        if raw is None:
            return default
        try:
            return int(raw)
        except ValueError:
            return default

    def get_float_setting(self, key: str, default: float = 0.0) -> float:
        raw = self.get_setting(key)
        if raw is None:
            return default
        try:
            return float(raw)
        except ValueError:
            return default

    def default_lang(self) -> str:
        val = self.get_setting("default_lang", DEFAULT_LANG)
        return val if val in LANGUAGES else DEFAULT_LANG

    def set_banner(self, file_id: str | None) -> None:
        self.set_setting("banner", file_id)
        if file_id is None:
            for lang in LANGUAGES:
                self.set_screen_media("catalog", lang, None, None)
        else:
            for lang in LANGUAGES:
                self.set_screen_media("catalog", lang, "photo", str(file_id))

    def banner(self) -> str | None:
        return self.get_setting("banner")

    # ------------------------------------------------------------------
    # Channels & Channel Localization
    # ------------------------------------------------------------------

    def channels(self, *, include_hidden: bool = False) -> list[Channel]:
        query = "SELECT * FROM channels" + ("" if include_hidden else " WHERE enabled = 1")
        query += " ORDER BY sort_order, created_at, chat_id"
        with self._lock:
            rows = self._connection.execute(query).fetchall()
        return [ch for row in rows if (ch := self._row_to_channel(row)) is not None]

    def channel(self, chat_id: int) -> Channel | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM channels WHERE chat_id = ?", (int(chat_id),)).fetchone()
        return self._row_to_channel(row)

    def add_channel(self, chat_id: int, title: str) -> None:
        title = self._clean_title(title)
        with self._lock, self._connection:
            try:
                self._connection.execute(
                    "INSERT INTO channels(chat_id, title, created_at) VALUES (?, ?, ?)",
                    (int(chat_id), title, int(time.time())),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("Канал с таким ID уже добавлен") from exc

    def update_channel(self, chat_id: int, **changes: Any) -> None:
        allowed = {"title", "description", "prices", "enabled", "sort_order", "icon_emoji_id", "button_style"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"Неизвестные поля канала: {', '.join(sorted(unknown))}")
        if not changes:
            return
        normalized: dict[str, Any] = {}
        if "title" in changes:
            normalized["title"] = self._clean_title(changes["title"])
        if "description" in changes:
            normalized["description"] = self._clean_description(changes["description"])
        if "prices" in changes:
            normalized["prices_json"] = json.dumps(
                self._clean_prices(changes["prices"]), ensure_ascii=False, sort_keys=True
            )
        if "enabled" in changes:
            normalized["enabled"] = int(bool(changes["enabled"]))
        if "sort_order" in changes:
            normalized["sort_order"] = int(changes["sort_order"])
        if "icon_emoji_id" in changes:
            normalized["icon_emoji_id"] = clean_emoji_id(changes["icon_emoji_id"])
        if "button_style" in changes:
            normalized["button_style"] = clean_style(changes["button_style"])
        assignments = ", ".join(f"{name} = ?" for name in normalized)
        with self._lock, self._connection:
            result = self._connection.execute(
                f"UPDATE channels SET {assignments} WHERE chat_id = ?",
                [*normalized.values(), int(chat_id)],
            )
            if result.rowcount != 1:
                raise ValueError("Канал не найден")

    def delete_channel(self, chat_id: int) -> bool:
        with self._lock, self._connection:
            result = self._connection.execute("DELETE FROM channels WHERE chat_id = ?", (int(chat_id),))
            return result.rowcount > 0

    def channel_locale(self, chat_id: int, lang: str) -> ChannelLocale | None:
        lang = self._clean_lang(lang)
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM channel_i18n WHERE chat_id = ? AND lang = ?",
                (int(chat_id), lang),
            ).fetchone()
        if row is None:
            return None
        return ChannelLocale(
            chat_id=int(row["chat_id"]),
            lang=str(row["lang"]),
            title=row["title"],
            description=row["description"],
            media_type=row["media_type"],
            media_file_id=row["media_file_id"],
        )

    def channel_locales(self, chat_id: int) -> dict[str, ChannelLocale]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM channel_i18n WHERE chat_id = ?", (int(chat_id),)
            ).fetchall()
        return {
            str(r["lang"]): ChannelLocale(
                int(r["chat_id"]),
                str(r["lang"]),
                r["title"],
                r["description"],
                r["media_type"],
                r["media_file_id"],
            )
            for r in rows
        }

    def set_channel_locale(
        self,
        chat_id: int,
        lang: str,
        *,
        title: Any = _UNSET,
        description: Any = _UNSET,
        media_type: Any = _UNSET,
        media_file_id: Any = _UNSET,
    ) -> None:
        lang = self._clean_lang(lang)
        current = self.channel_locale(chat_id, lang)
        new_title = current.title if current else None
        new_desc = current.description if current else None
        new_mtype = current.media_type if current else None
        new_mfid = current.media_file_id if current else None

        if title is not _UNSET:
            new_title = None if title is None else self._clean_title(title)
        if description is not _UNSET:
            new_desc = None if description is None else self._clean_description(description)
        if media_type is not _UNSET or media_file_id is not _UNSET:
            mt = None if media_type is _UNSET else media_type
            mf = None if media_file_id is _UNSET else media_file_id
            if mt is None or mf is None:
                new_mtype, new_mfid = None, None
            else:
                if mt not in VALID_MEDIA_TYPES:
                    raise ValueError("Неподдерживаемый тип медиа")
                new_mtype, new_mfid = str(mt), str(mf)

        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO channel_i18n(chat_id, lang, title, description, media_type, media_file_id)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(chat_id, lang) DO UPDATE SET
                    title = excluded.title,
                    description = excluded.description,
                    media_type = excluded.media_type,
                    media_file_id = excluded.media_file_id
                """,
                (int(chat_id), lang, new_title, new_desc, new_mtype, new_mfid),
            )

    def copy_channel_media_to_all(self, chat_id: int, source_lang: str) -> bool:
        loc = self.channel_locale(chat_id, source_lang)
        if not loc or not loc.media_type or not loc.media_file_id:
            return False
        for lang in LANGUAGES:
            if lang != source_lang:
                self.set_channel_locale(
                    chat_id, lang, media_type=loc.media_type, media_file_id=loc.media_file_id
                )
        return True

    def resolve_channel_view(
        self, channel: Channel, lang: str
    ) -> tuple[str, str, str | None, str | None]:
        """Return (title, description, media_type, media_file_id) localized with fallback."""
        locales = self.channel_locales(channel.chat_id)
        dlang = self.default_lang()
        loc = locales.get(lang)
        dloc = locales.get(dlang)

        title = (
            (loc.title if loc and loc.title else None)
            or (dloc.title if dloc and dloc.title else None)
            or channel.title
        )
        description = (
            (loc.description if loc and loc.description is not None else None)
            if (loc and loc.description)
            else None
        )
        if description is None:
            description = (dloc.description if dloc and dloc.description else None) or channel.description

        media_type = media_file_id = None
        for candidate in (loc, dloc, *locales.values()):
            if candidate and candidate.media_type and candidate.media_file_id:
                media_type, media_file_id = candidate.media_type, candidate.media_file_id
                break
        return title, description, media_type, media_file_id

    # ------------------------------------------------------------------
    # Bundles (VIP packages)
    # ------------------------------------------------------------------

    def _bundle_channel_ids(self, bundle_id: int) -> tuple[int, ...]:
        rows = self._connection.execute(
            "SELECT chat_id FROM bundle_channels WHERE bundle_id = ? ORDER BY chat_id",
            (int(bundle_id),),
        ).fetchall()
        return tuple(int(r["chat_id"]) for r in rows)

    def _row_to_bundle(self, row: sqlite3.Row | None) -> Bundle | None:
        if row is None:
            return None
        raw = json.loads(row["prices_json"])
        bid = int(row["id"])
        return Bundle(
            id=bid,
            title=str(row["title"]),
            description=str(row["description"]),
            prices={int(k): int(v) for k, v in raw.items()},
            channel_ids=self._bundle_channel_ids(bid),
            enabled=bool(row["enabled"]),
            sort_order=int(row["sort_order"]),
            icon_emoji_id=row["icon_emoji_id"],
            button_style=row["button_style"],
        )

    def bundles(self, *, include_hidden: bool = False) -> list[Bundle]:
        query = "SELECT * FROM bundles" + ("" if include_hidden else " WHERE enabled = 1")
        query += " ORDER BY sort_order, created_at, id"
        with self._lock:
            rows = self._connection.execute(query).fetchall()
            return [b for r in rows if (b := self._row_to_bundle(r)) is not None]

    def bundle(self, bundle_id: int) -> Bundle | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM bundles WHERE id = ?", (int(bundle_id),)).fetchone()
            return self._row_to_bundle(row)

    def add_bundle(self, title: str, channel_ids: list[int] | tuple[int, ...] = ()) -> Bundle:
        title = self._clean_title(title)
        now = int(time.time())
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO bundles(title, created_at) VALUES (?, ?)", (title, now)
            )
            bundle_id = int(cur.lastrowid)
            for cid in channel_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO bundle_channels(bundle_id, chat_id) VALUES (?, ?)",
                    (bundle_id, int(cid)),
                )
        created = self.bundle(bundle_id)
        if created is None:
            raise RuntimeError("Не удалось создать VIP-пакет")
        return created

    def update_bundle(self, bundle_id: int, **changes: Any) -> None:
        allowed = {"title", "description", "prices", "enabled", "sort_order", "icon_emoji_id", "button_style"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"Неизвестные поля пакета: {', '.join(sorted(unknown))}")
        if not changes:
            return
        normalized: dict[str, Any] = {}
        if "title" in changes:
            normalized["title"] = self._clean_title(changes["title"])
        if "description" in changes:
            normalized["description"] = self._clean_description(changes["description"])
        if "prices" in changes:
            normalized["prices_json"] = json.dumps(
                self._clean_prices(changes["prices"]), ensure_ascii=False, sort_keys=True
            )
        if "enabled" in changes:
            normalized["enabled"] = int(bool(changes["enabled"]))
        if "sort_order" in changes:
            normalized["sort_order"] = int(changes["sort_order"])
        if "icon_emoji_id" in changes:
            normalized["icon_emoji_id"] = clean_emoji_id(changes["icon_emoji_id"])
        if "button_style" in changes:
            normalized["button_style"] = clean_style(changes["button_style"])
        assignments = ", ".join(f"{name} = ?" for name in normalized)
        with self._lock, self._connection:
            result = self._connection.execute(
                f"UPDATE bundles SET {assignments} WHERE id = ?",
                [*normalized.values(), int(bundle_id)],
            )
            if result.rowcount != 1:
                raise ValueError("VIP-пакет не найден")

    def toggle_bundle_channel(self, bundle_id: int, chat_id: int) -> bool:
        """Toggle inclusion of a channel inside a bundle. Returns True if now included."""
        with self._lock, self._connection:
            exists = self._connection.execute(
                "SELECT 1 FROM bundle_channels WHERE bundle_id = ? AND chat_id = ?",
                (int(bundle_id), int(chat_id)),
            ).fetchone()
            if exists:
                self._connection.execute(
                    "DELETE FROM bundle_channels WHERE bundle_id = ? AND chat_id = ?",
                    (int(bundle_id), int(chat_id)),
                )
                return False
            self._connection.execute(
                "INSERT INTO bundle_channels(bundle_id, chat_id) VALUES (?, ?)",
                (int(bundle_id), int(chat_id)),
            )
            return True

    def delete_bundle(self, bundle_id: int) -> bool:
        with self._lock, self._connection:
            res = self._connection.execute("DELETE FROM bundles WHERE id = ?", (int(bundle_id),))
            return res.rowcount > 0

    def bundle_locale(self, bundle_id: int, lang: str) -> BundleLocale | None:
        lang = self._clean_lang(lang)
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM bundle_i18n WHERE bundle_id = ? AND lang = ?",
                (int(bundle_id), lang),
            ).fetchone()
        if row is None:
            return None
        return BundleLocale(
            int(row["bundle_id"]),
            str(row["lang"]),
            row["title"],
            row["description"],
            row["media_type"],
            row["media_file_id"],
        )

    def bundle_locales(self, bundle_id: int) -> dict[str, BundleLocale]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM bundle_i18n WHERE bundle_id = ?", (int(bundle_id),)
            ).fetchall()
        return {
            str(r["lang"]): BundleLocale(
                int(r["bundle_id"]),
                str(r["lang"]),
                r["title"],
                r["description"],
                r["media_type"],
                r["media_file_id"],
            )
            for r in rows
        }

    def set_bundle_locale(
        self,
        bundle_id: int,
        lang: str,
        *,
        title: Any = _UNSET,
        description: Any = _UNSET,
        media_type: Any = _UNSET,
        media_file_id: Any = _UNSET,
    ) -> None:
        lang = self._clean_lang(lang)
        current = self.bundle_locale(bundle_id, lang)
        new_title = current.title if current else None
        new_desc = current.description if current else None
        new_mtype = current.media_type if current else None
        new_mfid = current.media_file_id if current else None

        if title is not _UNSET:
            new_title = None if title is None else self._clean_title(title)
        if description is not _UNSET:
            new_desc = None if description is None else self._clean_description(description)
        if media_type is not _UNSET or media_file_id is not _UNSET:
            mt = None if media_type is _UNSET else media_type
            mf = None if media_file_id is _UNSET else media_file_id
            if mt is None or mf is None:
                new_mtype, new_mfid = None, None
            else:
                if mt not in VALID_MEDIA_TYPES:
                    raise ValueError("Неподдерживаемый тип медиа")
                new_mtype, new_mfid = str(mt), str(mf)

        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO bundle_i18n(bundle_id, lang, title, description, media_type, media_file_id)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(bundle_id, lang) DO UPDATE SET
                    title = excluded.title,
                    description = excluded.description,
                    media_type = excluded.media_type,
                    media_file_id = excluded.media_file_id
                """,
                (int(bundle_id), lang, new_title, new_desc, new_mtype, new_mfid),
            )

    def copy_bundle_media_to_all(self, bundle_id: int, source_lang: str) -> bool:
        loc = self.bundle_locale(bundle_id, source_lang)
        if not loc or not loc.media_type or not loc.media_file_id:
            return False
        for lang in LANGUAGES:
            if lang != source_lang:
                self.set_bundle_locale(
                    bundle_id, lang, media_type=loc.media_type, media_file_id=loc.media_file_id
                )
        return True

    def resolve_bundle_view(
        self, bundle: Bundle, lang: str
    ) -> tuple[str, str, str | None, str | None]:
        locales = self.bundle_locales(bundle.id)
        dlang = self.default_lang()
        loc = locales.get(lang)
        dloc = locales.get(dlang)

        title = (
            (loc.title if loc and loc.title else None)
            or (dloc.title if dloc and dloc.title else None)
            or bundle.title
        )
        description = (loc.description if loc and loc.description else None) or (
            dloc.description if dloc and dloc.description else None
        ) or bundle.description

        media_type = media_file_id = None
        for candidate in (loc, dloc, *locales.values()):
            if candidate and candidate.media_type and candidate.media_file_id:
                media_type, media_file_id = candidate.media_type, candidate.media_file_id
                break
        return title, description, media_type, media_file_id

    # ------------------------------------------------------------------
    # Screens, Buttons & Custom URL Links
    # ------------------------------------------------------------------

    def screen(self, screen_key: str, lang: str) -> ScreenConfig | None:
        lang = self._clean_lang(lang)
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM screens WHERE screen_key = ? AND lang = ?",
                (screen_key, lang),
            ).fetchone()
        if row is None:
            return None
        return ScreenConfig(
            str(row["screen_key"]),
            str(row["lang"]),
            row["text"],
            row["media_type"],
            row["media_file_id"],
        )

    def screens_for_key(self, screen_key: str) -> dict[str, ScreenConfig]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM screens WHERE screen_key = ?", (screen_key,)
            ).fetchall()
        return {
            str(r["lang"]): ScreenConfig(
                str(r["screen_key"]), str(r["lang"]), r["text"], r["media_type"], r["media_file_id"]
            )
            for r in rows
        }

    def set_screen_text(self, screen_key: str, lang: str, text: str | None) -> None:
        lang = self._clean_lang(lang)
        if text is not None:
            text = text.strip()
            if len(text) > MAX_SCREEN_TEXT:
                raise ValueError(f"Текст экрана не должен быть длиннее {MAX_SCREEN_TEXT} символов")
            if not text:
                text = None
        current = self.screen(screen_key, lang)
        mtype = current.media_type if current else None
        mfid = current.media_file_id if current else None
        now = int(time.time())
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO screens(screen_key, lang, text, media_type, media_file_id, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(screen_key, lang) DO UPDATE SET
                    text = excluded.text,
                    updated_at = excluded.updated_at
                """,
                (screen_key, lang, text, mtype, mfid, now),
            )

    def set_screen_media(
        self, screen_key: str, lang: str, media_type: str | None, media_file_id: str | None
    ) -> None:
        lang = self._clean_lang(lang)
        if media_type is None or media_file_id is None:
            media_type, media_file_id = None, None
        elif media_type not in VALID_MEDIA_TYPES:
            raise ValueError("Неподдерживаемый тип медиа")
        current = self.screen(screen_key, lang)
        text = current.text if current else None
        now = int(time.time())
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO screens(screen_key, lang, text, media_type, media_file_id, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(screen_key, lang) DO UPDATE SET
                    media_type = excluded.media_type,
                    media_file_id = excluded.media_file_id,
                    updated_at = excluded.updated_at
                """,
                (screen_key, lang, text, media_type, media_file_id, now),
            )

    def copy_screen_media_to_all(self, screen_key: str, source_lang: str) -> bool:
        cfg = self.screen(screen_key, source_lang)
        if not cfg or not cfg.media_type or not cfg.media_file_id:
            return False
        for lang in LANGUAGES:
            if lang != source_lang:
                self.set_screen_media(screen_key, lang, cfg.media_type, cfg.media_file_id)
        return True

    def reset_screen(self, screen_key: str, lang: str) -> None:
        lang = self._clean_lang(lang)
        with self._lock, self._connection:
            self._connection.execute(
                "DELETE FROM screens WHERE screen_key = ? AND lang = ?", (screen_key, lang)
            )

    def button(self, button_key: str, lang: str) -> ButtonConfig | None:
        lang = self._clean_lang(lang)
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM buttons WHERE button_key = ? AND lang = ?",
                (button_key, lang),
            ).fetchone()
        if row is None:
            return None
        return ButtonConfig(
            str(row["button_key"]), str(row["lang"]), row["text"], row["emoji_id"], row["style"]
        )

    def buttons_for_key(self, button_key: str) -> dict[str, ButtonConfig]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM buttons WHERE button_key = ?", (button_key,)
            ).fetchall()
        return {
            str(r["lang"]): ButtonConfig(
                str(r["button_key"]), str(r["lang"]), r["text"], r["emoji_id"], r["style"]
            )
            for r in rows
        }

    def set_button(
        self,
        button_key: str,
        lang: str,
        *,
        text: Any = _UNSET,
        emoji_id: Any = _UNSET,
        style: Any = _UNSET,
    ) -> None:
        lang = self._clean_lang(lang)
        current = self.button(button_key, lang)
        new_text = current.text if current else None
        new_emoji = current.emoji_id if current else None
        new_style = current.style if current else None

        if text is not _UNSET:
            if text is None or not str(text).strip():
                new_text = None
            else:
                cleaned = " ".join(str(text).split()).strip()
                if len(cleaned) > 64:
                    raise ValueError("Текст кнопки не должен быть длиннее 64 символов")
                new_text = cleaned
        if emoji_id is not _UNSET:
            new_emoji = "" if emoji_id == "" else clean_emoji_id(emoji_id)
        if style is not _UNSET:
            new_style = "" if style == "" else clean_style(style)

        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO buttons(button_key, lang, text, emoji_id, style)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(button_key, lang) DO UPDATE SET
                    text = excluded.text,
                    emoji_id = excluded.emoji_id,
                    style = excluded.style
                """,
                (button_key, lang, new_text, new_emoji, new_style),
            )

    def reset_button(self, button_key: str, lang: str) -> None:
        lang = self._clean_lang(lang)
        with self._lock, self._connection:
            self._connection.execute(
                "DELETE FROM buttons WHERE button_key = ? AND lang = ?", (button_key, lang)
            )

    def screen_links(self, screen_key: str, lang: str) -> list[ScreenLink]:
        lang = self._clean_lang(lang)
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM screen_links WHERE screen_key = ? AND lang = ? ORDER BY sort_order, id",
                (screen_key, lang),
            ).fetchall()
        return [
            ScreenLink(
                int(r["id"]),
                str(r["screen_key"]),
                str(r["lang"]),
                str(r["text"]),
                str(r["url"]),
                r["emoji_id"],
                r["style"],
                int(r["sort_order"]),
            )
            for r in rows
        ]

    def add_screen_link(
        self,
        screen_key: str,
        lang: str,
        text: str,
        url: str,
        *,
        emoji_id: str | None = None,
        style: str | None = None,
    ) -> int:
        lang = self._clean_lang(lang)
        text = " ".join(str(text).split()).strip()
        url = str(url).strip()
        if not 1 <= len(text) <= 64:
            raise ValueError("Название кнопки должно быть от 1 до 64 символов")
        if not url.startswith(("https://", "http://", "tg://")):
            raise ValueError("URL должен начинаться с https://, http:// или tg://")
        with self._lock, self._connection:
            cur = self._connection.execute(
                """
                INSERT INTO screen_links(screen_key, lang, text, url, emoji_id, style)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (screen_key, lang, text, url, clean_emoji_id(emoji_id), clean_style(style)),
            )
            return int(cur.lastrowid)

    def delete_screen_link(self, link_id: int) -> bool:
        with self._lock, self._connection:
            res = self._connection.execute("DELETE FROM screen_links WHERE id = ?", (int(link_id),))
            return res.rowcount > 0

    # ------------------------------------------------------------------
    # Users & Localization
    # ------------------------------------------------------------------

    def record_user(
        self,
        user_id: int,
        username: str | None = None,
        first_name: str | None = None,
        *,
        language_code: str | None = None,
        utm_source: str | None = None,
        referrer_id: int | None = None,
    ) -> tuple[UserProfile, bool]:
        """Upsert a user and return (UserProfile, is_new)."""
        now = int(time.time())
        uid = int(user_id)
        clean_utm = str(utm_source).strip()[:64] if utm_source else None
        clean_ref = int(referrer_id) if referrer_id and int(referrer_id) != uid else None
        detected = normalize_lang(language_code, self.default_lang())

        with self._tx() as conn:
            existing = conn.execute(
                "SELECT * FROM users WHERE user_id = ?", (uid,)
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO users(
                        user_id, username, first_name, language_code, lang, lang_manual,
                        created_at, last_seen, utm_source, referrer_id, is_blocked
                    ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, 0)
                    """,
                    (uid, username, first_name, language_code, detected, now, now, clean_utm, clean_ref),
                )
                if clean_ref is not None:
                    conn.execute(
                        "INSERT OR IGNORE INTO referrals(invitee_id, referrer_id, created_at) VALUES (?, ?, ?)",
                        (uid, clean_ref, now),
                    )
                is_new = True
            else:
                new_lang = str(existing["lang"] or detected)
                if not existing["lang_manual"] and language_code:
                    new_lang = detected
                conn.execute(
                    """
                    UPDATE users
                    SET username = COALESCE(?, username),
                        first_name = COALESCE(?, first_name),
                        language_code = COALESCE(?, language_code),
                        lang = ?,
                        last_seen = ?,
                        utm_source = COALESCE(utm_source, ?),
                        is_blocked = 0
                    WHERE user_id = ?
                    """,
                    (username, first_name, language_code, new_lang, now, clean_utm, uid),
                )
                is_new = False
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        profile = self._row_to_user(row)
        if profile is None:
            raise RuntimeError("Не удалось сохранить пользователя")
        return profile, is_new

    def user(self, user_id: int) -> UserProfile | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM users WHERE user_id = ?", (int(user_id),)
            ).fetchone()
        return self._row_to_user(row)

    def find_user(self, query: str) -> UserProfile | None:
        raw = str(query or "").strip()
        if not raw:
            return None
        parsed_id: int | None = None
        if raw.removeprefix("-").isdigit():
            parsed_id = int(raw)
        with self._lock:
            if parsed_id is not None:
                row = self._connection.execute(
                    "SELECT * FROM users WHERE user_id = ?", (parsed_id,)
                ).fetchone()
            else:
                uname = raw.lstrip("@").lower()
                row = self._connection.execute(
                    "SELECT * FROM users WHERE LOWER(username) = ?", (uname,)
                ).fetchone()
        return self._row_to_user(row)

    def list_users(
        self, *, limit: int = 15, offset: int = 0, only_active_subs: bool = False, now: int | None = None
    ) -> list[UserProfile]:
        now = int(time.time()) if now is None else int(now)
        with self._lock:
            if only_active_subs:
                rows = self._connection.execute(
                    """
                    SELECT DISTINCT u.* FROM users u
                    JOIN subscriptions s ON s.user_id = u.user_id
                    WHERE s.expires_at > ?
                    ORDER BY u.last_seen DESC
                    LIMIT ? OFFSET ?
                    """,
                    (now, int(limit), int(offset)),
                ).fetchall()
            else:
                rows = self._connection.execute(
                    "SELECT * FROM users ORDER BY last_seen DESC LIMIT ? OFFSET ?",
                    (int(limit), int(offset)),
                ).fetchall()
        return [u for r in rows if (u := self._row_to_user(r)) is not None]

    def user_lang(self, user_id: int, tg_language_code: str | None = None) -> str:
        profile = self.user(user_id)
        if profile and profile.lang in LANGUAGES:
            return profile.lang
        return normalize_lang(tg_language_code, self.default_lang())

    def set_user_lang(self, user_id: int, lang: str, *, manual: bool = True) -> None:
        lang = self._clean_lang(lang)
        now = int(time.time())
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO users(user_id, lang, lang_manual, created_at, last_seen)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET lang = excluded.lang, lang_manual = excluded.lang_manual
                """,
                (int(user_id), lang, int(bool(manual)), now, now),
            )

    def set_user_blocked(self, user_id: int, blocked: bool = True) -> None:
        with self._lock, self._connection:
            self._connection.execute(
                "UPDATE users SET is_blocked = ? WHERE user_id = ?",
                (int(bool(blocked)), int(user_id)),
            )

    def set_user_promo(self, user_id: int, code: str | None) -> None:
        clean = str(code).strip().upper() if code else None
        with self._lock, self._connection:
            self._connection.execute(
                "UPDATE users SET active_promo = ? WHERE user_id = ?", (clean, int(user_id))
            )

    # ------------------------------------------------------------------
    # Promo Codes
    # ------------------------------------------------------------------

    def promos(self, *, include_system: bool = False) -> list[PromoCode]:
        query = "SELECT * FROM promocodes"
        if not include_system:
            query += " WHERE is_system = 0"
        query += " ORDER BY created_at DESC"
        with self._lock:
            rows = self._connection.execute(query).fetchall()
        return [p for r in rows if (p := self._row_to_promo(r)) is not None]

    def system_promos_count(self) -> int:
        with self._lock:
            return int(
                self._connection.execute("SELECT COUNT(*) FROM promocodes WHERE is_system = 1").fetchone()[0]
            )

    def promo(self, code: str) -> PromoCode | None:
        clean = str(code or "").strip().upper()
        if not clean:
            return None
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM promocodes WHERE code = ?", (clean,)
            ).fetchone()
        return self._row_to_promo(row)

    def create_promo(
        self,
        code: str,
        kind: str,
        value: int,
        *,
        max_uses: int | None = None,
        expires_at: int | None = None,
        target_type: str | None = None,
        target_id: int | None = None,
        is_system: bool = False,
    ) -> PromoCode:
        clean = str(code).strip().upper()
        if not 2 <= len(clean) <= 32 or not all(
            ch.isascii() and (ch.isalnum() or ch in {"_", "-"}) for ch in clean
        ):
            raise ValueError("Код должен содержать от 2 до 32 латинских букв/цифр (A-Z, 0-9, _, -)")
        if kind not in {"percent", "stars", "trial"}:
            raise ValueError("Неизвестный тип промокода")
        value = int(value)
        if kind == "percent" and not 1 <= value <= 100:
            raise ValueError("Скидка в процентах должна быть от 1 до 100")
        if kind == "stars" and not 1 <= value <= MAX_STARS:
            raise ValueError(f"Скидка в звёздах должна быть от 1 до {MAX_STARS}")
        if kind == "trial" and not MIN_DAYS <= value <= MAX_DAYS:
            raise ValueError(f"Пробные дни должны быть от {MIN_DAYS} до {MAX_DAYS}")
        if max_uses is not None and int(max_uses) <= 0:
            max_uses = None
        now = int(time.time())
        with self._tx() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO promocodes(
                        code, kind, value, max_uses, expires_at,
                        target_type, target_id, enabled, created_at, is_system
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (clean, kind, value, max_uses, expires_at, target_type, target_id, now, int(bool(is_system))),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("Такой промокод уже существует") from exc
        created = self.promo(clean)
        if created is None:
            raise RuntimeError("Не удалось создать промокод")
        return created

    def toggle_promo(self, code: str) -> bool:
        clean = str(code).strip().upper()
        with self._lock, self._connection:
            row = self._connection.execute(
                "SELECT enabled FROM promocodes WHERE code = ?", (clean,)
            ).fetchone()
            if row is None:
                raise ValueError("Промокод не найден")
            new_val = 0 if row["enabled"] else 1
            self._connection.execute(
                "UPDATE promocodes SET enabled = ? WHERE code = ?", (new_val, clean)
            )
            return bool(new_val)

    def delete_promo(self, code: str) -> bool:
        clean = str(code).strip().upper()
        with self._lock, self._connection:
            res = self._connection.execute("DELETE FROM promocodes WHERE code = ?", (clean,))
            return res.rowcount > 0

    def validate_promo(
        self,
        code: str,
        user_id: int,
        *,
        target_type: str | None = None,
        target_id: int | None = None,
        now: int | None = None,
    ) -> tuple[PromoCode | None, str | None]:
        """Validate a promo code. Returns (PromoCode, None) or (None, error_i18n_key)."""
        now = int(time.time()) if now is None else int(now)
        item = self.promo(code)
        if item is None or not item.enabled:
            return None, "promo_invalid"
        if item.expires_at is not None and item.expires_at <= now:
            return None, "promo_expired"
        if item.max_uses is not None and item.used_count >= item.max_uses:
            return None, "promo_exhausted"
        with self._lock:
            used = self._connection.execute(
                "SELECT 1 FROM promo_redemptions WHERE code = ? AND user_id = ?",
                (item.code, int(user_id)),
            ).fetchone()
        if used is not None:
            return None, "promo_already_used"
        if (
            target_type
            and item.target_type
            and (
                item.target_type != target_type
                or (
                    item.target_id is not None
                    and target_id is not None
                    and item.target_id != int(target_id)
                )
            )
        ):
            return None, "promo_wrong_target"
        return item, None

    @staticmethod
    def apply_discount(stars: int, promo: PromoCode | None) -> tuple[int, int]:
        """Return (final_stars, discount_stars) for a discount promo."""
        if promo is None or promo.kind == "trial":
            return int(stars), 0
        if promo.kind == "percent":
            discount = (int(stars) * int(promo.value)) // 100
            if promo.value == 100:
                return 0, int(stars)
            discount = max(1, discount) if stars > 1 else 0
            final = max(1, int(stars) - discount)
            return final, int(stars) - final
        if promo.kind == "stars":
            discount = min(int(stars), int(promo.value))
            final = max(0, int(stars) - discount)
            return final, int(stars) - final
        return int(stars), 0

    def redeem_promo(self, code: str, user_id: int, order_payload: str | None = None) -> bool:
        clean = str(code).strip().upper()
        now = int(time.time())
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO promo_redemptions(code, user_id, redeemed_at, order_payload) VALUES (?, ?, ?, ?)",
                (clean, int(user_id), now, order_payload),
            )
            if cur.rowcount > 0:
                conn.execute("UPDATE promocodes SET used_count = used_count + 1 WHERE code = ?", (clean,))
            conn.execute(
                "UPDATE users SET active_promo = NULL WHERE user_id = ? AND active_promo = ?",
                (int(user_id), clean),
            )
            return cur.rowcount > 0

    def try_redeem_promo(
        self,
        code: str,
        user_id: int,
        *,
        target_type: str | None = None,
        target_id: int | None = None,
        order_payload: str | None = None,
        now: int | None = None,
    ) -> tuple[PromoCode | None, str | None]:
        """Atomically validate AND redeem a promo code inside one transaction.

        Prevents race conditions / double-tap exploitation on free trials and 100% discounts.
        """
        now = int(time.time()) if now is None else int(now)
        uid = int(user_id)
        clean = str(code or "").strip().upper()
        if not clean:
            return None, "promo_invalid"
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM promocodes WHERE code = ?", (clean,)).fetchone()
            item = self._row_to_promo(row)
            if item is None or not item.enabled:
                return None, "promo_invalid"
            if item.expires_at is not None and item.expires_at <= now:
                return None, "promo_expired"
            if item.max_uses is not None and item.used_count >= item.max_uses:
                return None, "promo_exhausted"
            used = conn.execute(
                "SELECT 1 FROM promo_redemptions WHERE code = ? AND user_id = ?", (item.code, uid)
            ).fetchone()
            if used is not None:
                return None, "promo_already_used"
            if (
                target_type
                and item.target_type
                and (
                    item.target_type != target_type
                    or (
                        item.target_id is not None
                        and target_id is not None
                        and item.target_id != int(target_id)
                    )
                )
            ):
                return None, "promo_wrong_target"
            cur = conn.execute(
                "INSERT OR IGNORE INTO promo_redemptions(code, user_id, redeemed_at, order_payload) VALUES (?, ?, ?, ?)",
                (item.code, uid, now, order_payload),
            )
            if cur.rowcount == 0:
                return None, "promo_already_used"
            conn.execute("UPDATE promocodes SET used_count = used_count + 1 WHERE code = ?", (item.code,))
            conn.execute(
                "UPDATE users SET active_promo = NULL WHERE user_id = ? AND active_promo = ?",
                (uid, item.code),
            )
            return item, None

    # ------------------------------------------------------------------
    # Referrals
    # ------------------------------------------------------------------

    def referral_for_invitee(self, invitee_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM referrals WHERE invitee_id = ?", (int(invitee_id),)
            ).fetchone()
        return dict(row) if row else None

    def referral_stats(self, referrer_id: int) -> dict[str, int]:
        rid = int(referrer_id)
        with self._lock:
            invited = self._connection.execute(
                "SELECT COUNT(*) FROM referrals WHERE referrer_id = ?", (rid,)
            ).fetchone()[0]
            buyers = self._connection.execute(
                "SELECT COUNT(*) FROM referrals WHERE referrer_id = ? AND rewarded_at IS NOT NULL",
                (rid,),
            ).fetchone()[0]
            earned_days = self._connection.execute(
                "SELECT COALESCE(SUM(reward_days), 0) FROM referrals WHERE referrer_id = ?",
                (rid,),
            ).fetchone()[0]
        return {"invited": int(invited), "buyers": int(buyers), "earned_days": int(earned_days)}

    def mark_referral_rewarded(
        self, invitee_id: int, reward_days: int, reward_type: str = "days"
    ) -> None:
        now = int(time.time())
        with self._lock, self._connection:
            self._connection.execute(
                """
                UPDATE referrals
                SET rewarded_at = ?, reward_days = ?, reward_type = ?
                WHERE invitee_id = ? AND rewarded_at IS NULL
                """,
                (now, int(reward_days), reward_type, int(invitee_id)),
            )

    # ------------------------------------------------------------------
    # Orders, Payments & Subscriptions
    # ------------------------------------------------------------------

    def create_order(
        self,
        payload: str,
        user_id: int,
        chat_id: int,
        days: int,
        stars: int,
        *,
        bundle_id: int | None = None,
        promo_code: str | None = None,
        discount_stars: int = 0,
    ) -> None:
        if not payload or len(payload) > 128:
            raise ValueError("Некорректный идентификатор заказа")
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT OR REPLACE INTO orders(
                    payload, user_id, chat_id, days, stars, created_at,
                    bundle_id, promo_code, discount_stars, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (
                    payload,
                    int(user_id),
                    int(chat_id),
                    int(days),
                    int(stars),
                    int(time.time()),
                    int(bundle_id) if bundle_id is not None else None,
                    promo_code,
                    int(discount_stars),
                ),
            )

    def order(self, payload: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                """
                SELECT user_id, chat_id, days, stars, created_at,
                       bundle_id, promo_code, discount_stars, status
                FROM orders WHERE payload = ?
                """,
                (payload,),
            ).fetchone()
        if row is None:
            return None
        return {
            "user_id": int(row["user_id"]),
            "chat_id": int(row["chat_id"]),
            "days": int(row["days"]),
            "stars": int(row["stars"]),
            "created_at": int(row["created_at"]),
            "bundle_id": int(row["bundle_id"]) if row["bundle_id"] is not None else None,
            "promo_code": row["promo_code"],
            "discount_stars": int(row["discount_stars"] or 0),
            "status": str(row["status"] or "pending"),
        }

    def _has_prior_payment(self, user_id: int) -> bool:
        row = self._connection.execute(
            "SELECT 1 FROM payments WHERE user_id = ? LIMIT 1", (int(user_id),)
        ).fetchone()
        return row is not None

    def activate_subscription(
        self,
        *,
        user_id: int,
        chat_id: int,
        days: int,
        stars: int,
        telegram_charge_id: str,
        now: int | None = None,
        promo_code: str | None = None,
        discount_stars: int = 0,
        order_payload: str | None = None,
        source: str = "payment",
    ) -> Subscription:
        if not MIN_DAYS <= days <= MAX_DAYS or not 0 <= stars <= MAX_STARS:
            raise ValueError("Некорректные параметры платежа")
        now = int(time.time()) if now is None else int(now)
        uid, cid = int(user_id), int(chat_id)
        with self._tx() as conn:
            existing = conn.execute(
                "SELECT expires_at FROM payments WHERE telegram_charge_id = ?", (telegram_charge_id,)
            ).fetchone()
            if existing is None:
                current = conn.execute(
                    "SELECT expires_at FROM subscriptions WHERE user_id = ? AND chat_id = ?",
                    (uid, cid),
                ).fetchone()
                is_renewal = int(bool(current is not None or self._has_prior_payment(uid)))
                base = max(now, int(current["expires_at"])) if current else now
                expires_at = base + int(days) * 86400
                user_row = conn.execute(
                    "SELECT utm_source, lang FROM users WHERE user_id = ?", (uid,)
                ).fetchone()
                utm = user_row["utm_source"] if user_row else None
                lang = user_row["lang"] if user_row else None

                conn.execute(
                    """
                    INSERT INTO subscriptions(user_id, chat_id, expires_at, reminded_for, source)
                    VALUES (?, ?, ?, NULL, ?)
                    ON CONFLICT(user_id, chat_id) DO UPDATE SET
                        expires_at = excluded.expires_at,
                        reminded_for = NULL,
                        source = excluded.source
                    """,
                    (uid, cid, expires_at, source),
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO payments(
                        telegram_charge_id, user_id, chat_id, days, stars, paid_at, expires_at,
                        bundle_id, promo_code, discount_stars, is_renewal, utm_source, lang
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?)
                    """,
                    (
                        telegram_charge_id,
                        uid,
                        cid,
                        int(days),
                        int(stars),
                        now,
                        expires_at,
                        promo_code,
                        int(discount_stars),
                        is_renewal,
                        utm,
                        lang,
                    ),
                )
                if order_payload:
                    conn.execute(
                        "UPDATE orders SET status = 'paid' WHERE payload = ?", (order_payload,)
                    )
                else:
                    conn.execute(
                        "UPDATE orders SET status = 'paid' WHERE user_id = ? AND chat_id = ? AND status = 'pending'",
                        (uid, cid),
                    )
            row = conn.execute(
                "SELECT * FROM subscriptions WHERE user_id = ? AND chat_id = ?", (uid, cid)
            ).fetchone()
        result = self._row_to_subscription(row)
        if result is None:
            raise RuntimeError("Не удалось активировать подписку")
        return result

    def activate_bundle_subscription(
        self,
        *,
        user_id: int,
        bundle_id: int,
        days: int,
        stars: int,
        telegram_charge_id: str,
        now: int | None = None,
        promo_code: str | None = None,
        discount_stars: int = 0,
        order_payload: str | None = None,
        source: str = "bundle",
    ) -> list[Subscription]:
        bundle = self.bundle(bundle_id)
        if bundle is None or not bundle.channel_ids:
            raise ValueError("VIP-пакет не найден или не содержит каналов")
        if not MIN_DAYS <= days <= MAX_DAYS or not 0 <= stars <= MAX_STARS:
            raise ValueError("Некорректные параметры платежа")
        now = int(time.time()) if now is None else int(now)
        uid = int(user_id)
        subs: list[Subscription] = []
        with self._tx() as conn:
            existing = conn.execute(
                "SELECT expires_at FROM payments WHERE telegram_charge_id = ?", (telegram_charge_id,)
            ).fetchone()
            if existing is None:
                is_renewal = int(self._has_prior_payment(uid))
                user_row = conn.execute(
                    "SELECT utm_source, lang FROM users WHERE user_id = ?", (uid,)
                ).fetchone()
                utm = user_row["utm_source"] if user_row else None
                lang = user_row["lang"] if user_row else None
                max_expiry = now + int(days) * 86400
                for cid in bundle.channel_ids:
                    current = conn.execute(
                        "SELECT expires_at FROM subscriptions WHERE user_id = ? AND chat_id = ?",
                        (uid, cid),
                    ).fetchone()
                    base = max(now, int(current["expires_at"])) if current else now
                    exp = base + int(days) * 86400
                    max_expiry = max(max_expiry, exp)
                    conn.execute(
                        """
                        INSERT INTO subscriptions(user_id, chat_id, expires_at, reminded_for, source)
                        VALUES (?, ?, ?, NULL, ?)
                        ON CONFLICT(user_id, chat_id) DO UPDATE SET
                            expires_at = excluded.expires_at,
                            reminded_for = NULL,
                            source = excluded.source
                        """,
                        (uid, cid, exp, source),
                    )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO payments(
                        telegram_charge_id, user_id, chat_id, days, stars, paid_at, expires_at,
                        bundle_id, promo_code, discount_stars, is_renewal, utm_source, lang
                    ) VALUES (?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        telegram_charge_id,
                        uid,
                        int(days),
                        int(stars),
                        now,
                        max_expiry,
                        int(bundle_id),
                        promo_code,
                        int(discount_stars),
                        is_renewal,
                        utm,
                        lang,
                    ),
                )
                if order_payload:
                    conn.execute(
                        "UPDATE orders SET status = 'paid' WHERE payload = ?", (order_payload,)
                    )
            for cid in bundle.channel_ids:
                row = conn.execute(
                    "SELECT * FROM subscriptions WHERE user_id = ? AND chat_id = ?", (uid, cid)
                ).fetchone()
                sub = self._row_to_subscription(row)
                if sub is not None:
                    subs.append(sub)
        return subs

    def grant_manual_access(
        self,
        user_id: int,
        chat_id: int,
        days: int,
        *,
        source: str = "manual",
        now: int | None = None,
    ) -> Subscription:
        if not MIN_DAYS <= int(days) <= MAX_DAYS:
            raise ValueError(f"Срок должен быть от {MIN_DAYS} до {MAX_DAYS} дней")
        now = int(time.time()) if now is None else int(now)
        uid, cid = int(user_id), int(chat_id)
        with self._lock, self._connection:
            current = self._connection.execute(
                "SELECT expires_at FROM subscriptions WHERE user_id = ? AND chat_id = ?", (uid, cid)
            ).fetchone()
            base = max(now, int(current["expires_at"])) if current else now
            expires_at = base + int(days) * 86400
            self._connection.execute(
                """
                INSERT INTO subscriptions(user_id, chat_id, expires_at, reminded_for, source)
                VALUES (?, ?, ?, NULL, ?)
                ON CONFLICT(user_id, chat_id) DO UPDATE SET
                    expires_at = excluded.expires_at,
                    reminded_for = NULL,
                    source = excluded.source
                """,
                (uid, cid, expires_at, source),
            )
            row = self._connection.execute(
                "SELECT * FROM subscriptions WHERE user_id = ? AND chat_id = ?", (uid, cid)
            ).fetchone()
        sub = self._row_to_subscription(row)
        if sub is None:
            raise RuntimeError("Не удалось выдать доступ")
        return sub

    def revoke_subscription(self, user_id: int, chat_id: int) -> bool:
        with self._lock, self._connection:
            res = self._connection.execute(
                "DELETE FROM subscriptions WHERE user_id = ? AND chat_id = ?",
                (int(user_id), int(chat_id)),
            )
            return res.rowcount > 0

    def payment(self, telegram_charge_id: str) -> PaymentRecord | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM payments WHERE telegram_charge_id = ?", (telegram_charge_id,)
            ).fetchone()
        return self._row_to_payment(row)

    def payment_by_rowid(self, rowid: int) -> PaymentRecord | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM payments WHERE rowid = ?", (int(rowid),)
            ).fetchone()
        return self._row_to_payment(row)

    def user_payments_with_rowid(
        self, user_id: int, *, limit: int = 15
    ) -> list[tuple[int, PaymentRecord]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT rowid, * FROM payments WHERE user_id = ? ORDER BY paid_at DESC, rowid DESC LIMIT ?",
                (int(user_id), int(limit)),
            ).fetchall()
        out: list[tuple[int, PaymentRecord]] = []
        for r in rows:
            p = self._row_to_payment(r)
            if p is not None:
                out.append((int(r["rowid"]), p))
        return out

    def user_payments(self, user_id: int, *, limit: int = 15) -> list[PaymentRecord]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM payments WHERE user_id = ? ORDER BY paid_at DESC, rowid DESC LIMIT ?",
                (int(user_id), int(limit)),
            ).fetchall()
        return [p for r in rows if (p := self._row_to_payment(r)) is not None]

    def recent_payments(self, *, limit: int = 15, offset: int = 0) -> list[PaymentRecord]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM payments ORDER BY paid_at DESC, rowid DESC LIMIT ? OFFSET ?",
                (int(limit), int(offset)),
            ).fetchall()
        return [p for r in rows if (p := self._row_to_payment(r)) is not None]

    def mark_payment_refunded(
        self, telegram_charge_id: str, now: int | None = None
    ) -> PaymentRecord | None:
        now = int(time.time()) if now is None else int(now)
        with self._lock, self._connection:
            self._connection.execute(
                "UPDATE payments SET refunded_at = ? WHERE telegram_charge_id = ? AND refunded_at IS NULL",
                (now, telegram_charge_id),
            )
            row = self._connection.execute(
                "SELECT * FROM payments WHERE telegram_charge_id = ?", (telegram_charge_id,)
            ).fetchone()
        return self._row_to_payment(row)

    def subscription(self, user_id: int, chat_id: int) -> Subscription | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM subscriptions WHERE user_id = ? AND chat_id = ?",
                (int(user_id), int(chat_id)),
            ).fetchone()
        return self._row_to_subscription(row)

    def subscriptions(
        self, user_id: int, *, include_expired: bool = False, now: int | None = None
    ) -> list[Subscription]:
        now = int(time.time()) if now is None else int(now)
        query, params = "SELECT * FROM subscriptions WHERE user_id = ?", [int(user_id)]
        if not include_expired:
            query += " AND expires_at > ?"
            params.append(now)
        query += " ORDER BY expires_at"
        with self._lock:
            rows = self._connection.execute(query, params).fetchall()
        return [s for r in rows if (s := self._row_to_subscription(r)) is not None]

    def expired(self, now: int | None = None) -> list[Subscription]:
        now = int(time.time()) if now is None else int(now)
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM subscriptions WHERE expires_at <= ?", (now,)
            ).fetchall()
        return [s for r in rows if (s := self._row_to_subscription(r)) is not None]

    def due_reminders(self, now: int | None = None) -> list[Subscription]:
        now = int(time.time()) if now is None else int(now)
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT * FROM subscriptions
                WHERE expires_at > ? AND expires_at <= ?
                  AND (reminded_for IS NULL OR reminded_for != expires_at)
                """,
                (now, now + REMINDER_WINDOW),
            ).fetchall()
        return [s for r in rows if (s := self._row_to_subscription(r)) is not None]

    def mark_removed(self, sub: Subscription) -> None:
        with self._lock, self._connection:
            self._connection.execute(
                "DELETE FROM subscriptions WHERE user_id = ? AND chat_id = ? AND expires_at <= ?",
                (sub.user_id, sub.chat_id, sub.expires_at),
            )

    def mark_reminded(self, sub: Subscription) -> None:
        with self._lock, self._connection:
            self._connection.execute(
                "UPDATE subscriptions SET reminded_for = expires_at WHERE user_id = ? AND chat_id = ? AND expires_at = ?",
                (sub.user_id, sub.chat_id, sub.expires_at),
            )

    # ------------------------------------------------------------------
    # Events & Broadcasts
    # ------------------------------------------------------------------

    def log_event(
        self,
        user_id: int,
        event: str,
        *,
        target_id: int | None = None,
        meta: str | None = None,
        now: int | None = None,
    ) -> None:
        now = int(time.time()) if now is None else int(now)
        with self._lock, self._connection:
            self._connection.execute(
                "INSERT INTO events(user_id, event, target_id, meta, created_at) VALUES (?, ?, ?, ?, ?)",
                (int(user_id), str(event), int(target_id) if target_id is not None else None, meta, now),
            )

    def segment_user_ids(
        self, segment: str, segment_arg: str | None = None, *, now: int | None = None
    ) -> list[int]:
        now = int(time.time()) if now is None else int(now)
        with self._lock:
            if segment == "all":
                rows = self._connection.execute(
                    "SELECT user_id FROM users WHERE is_blocked = 0"
                ).fetchall()
            elif segment == "lang" and segment_arg:
                rows = self._connection.execute(
                    "SELECT user_id FROM users WHERE is_blocked = 0 AND lang = ?",
                    (segment_arg,),
                ).fetchall()
            elif segment == "active":
                rows = self._connection.execute(
                    """
                    SELECT DISTINCT u.user_id FROM users u
                    JOIN subscriptions s ON s.user_id = u.user_id
                    WHERE u.is_blocked = 0 AND s.expires_at > ?
                    """,
                    (now,),
                ).fetchall()
            elif segment == "expired":
                rows = self._connection.execute(
                    """
                    SELECT DISTINCT u.user_id FROM users u
                    JOIN payments p ON p.user_id = u.user_id
                    WHERE u.is_blocked = 0
                      AND NOT EXISTS (
                          SELECT 1 FROM subscriptions s
                          WHERE s.user_id = u.user_id AND s.expires_at > ?
                      )
                    """,
                    (now,),
                ).fetchall()
            elif segment == "non_buyers":
                rows = self._connection.execute(
                    """
                    SELECT u.user_id FROM users u
                    WHERE u.is_blocked = 0
                      AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.user_id = u.user_id)
                    """
                ).fetchall()
            elif segment == "channel" and segment_arg:
                rows = self._connection.execute(
                    """
                    SELECT DISTINCT u.user_id FROM users u
                    JOIN subscriptions s ON s.user_id = u.user_id
                    WHERE u.is_blocked = 0 AND s.chat_id = ? AND s.expires_at > ?
                    """,
                    (int(segment_arg), now),
                ).fetchall()
            else:
                rows = []
        return [int(r["user_id"]) for r in rows]

    def create_broadcast(
        self,
        segment: str,
        segment_arg: str | None,
        text: str | None,
        media_type: str | None,
        media_file_id: str | None,
        buttons: list[dict[str, Any]],
        total: int,
    ) -> int:
        now = int(time.time())
        with self._lock, self._connection:
            cur = self._connection.execute(
                """
                INSERT INTO broadcasts(
                    segment, segment_arg, text, media_type, media_file_id,
                    buttons_json, total, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    segment,
                    segment_arg,
                    text,
                    media_type,
                    media_file_id,
                    json.dumps(buttons, ensure_ascii=False),
                    int(total),
                    now,
                ),
            )
            return int(cur.lastrowid)

    def finish_broadcast(self, broadcast_id: int, sent: int, failed: int) -> None:
        with self._lock, self._connection:
            self._connection.execute(
                "UPDATE broadcasts SET sent = ?, failed = ?, finished_at = ? WHERE id = ?",
                (int(sent), int(failed), int(time.time()), int(broadcast_id)),
            )

    def recent_broadcasts(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM broadcasts ORDER BY created_at DESC, id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Automated Nudges (Abandoned Checkout & Churned Win-Back)
    # ------------------------------------------------------------------

    def record_nudge(
        self,
        user_id: int,
        kind: str,
        target_key: str,
        *,
        promo_code: str | None = None,
        now: int | None = None,
    ) -> bool:
        """Atomically record a nudge; returns True if newly recorded, False if duplicate."""
        now = int(time.time()) if now is None else int(now)
        with self._tx() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO user_nudges(user_id, kind, target_key, promo_code, sent_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (int(user_id), str(kind), str(target_key), promo_code, now),
            )
            return cur.rowcount > 0

    def due_abandoned_checkouts(
        self,
        delay_seconds: int = 7200,
        *,
        max_age_seconds: int = 48 * 3600,
        cooldown_seconds: int = 24 * 3600,
        now: int | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Return latest unpaid checkout per user eligible for an abandoned-checkout nudge."""
        now = int(time.time()) if now is None else int(now)
        cutoff_hi = now - max(60, int(delay_seconds))
        cutoff_lo = now - max(int(max_age_seconds), int(delay_seconds) + 3600)
        cooldown_since = now - int(cooldown_seconds)
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT o.payload, o.user_id, o.chat_id, o.bundle_id, o.days, o.stars, o.created_at
                FROM orders o
                LEFT JOIN users u ON u.user_id = o.user_id
                WHERE o.status = 'pending'
                  AND o.stars > 0
                  AND o.created_at <= ?
                  AND o.created_at >= ?
                  AND COALESCE(u.is_blocked, 0) = 0
                  AND o.created_at = (
                      SELECT MAX(o2.created_at)
                      FROM orders o2
                      WHERE o2.user_id = o.user_id AND o2.status = 'pending'
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM payments p
                      WHERE p.user_id = o.user_id AND p.paid_at >= o.created_at
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM user_nudges n
                      WHERE n.user_id = o.user_id AND n.kind = 'checkout'
                        AND (n.target_key = o.payload OR n.sent_at >= ?)
                  )
                GROUP BY o.user_id
                ORDER BY o.created_at ASC
                LIMIT ?
                """,
                (cutoff_hi, cutoff_lo, cooldown_since, int(limit)),
            ).fetchall()

        eligible: list[dict[str, Any]] = []
        for r in rows:
            bid = int(r["bundle_id"]) if r["bundle_id"] is not None else None
            cid = int(r["chat_id"])
            if bid is not None:
                bd = self.bundle(bid)
                if not bd or not bd.enabled or not bd.prices or not bd.channel_ids:
                    continue
            else:
                ch = self.channel(cid)
                if not ch or not ch.enabled or not ch.prices:
                    continue
            eligible.append(
                {
                    "payload": str(r["payload"]),
                    "user_id": int(r["user_id"]),
                    "chat_id": cid,
                    "bundle_id": bid,
                    "days": int(r["days"]),
                    "stars": int(r["stars"]),
                    "created_at": int(r["created_at"]),
                }
            )
        return eligible

    def due_winback_subscribers(
        self,
        after_days: int = 3,
        *,
        window_days: int = 7,
        cooldown_days: int = 7,
        now: int | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Return expired former buyers eligible for a comeback win-back nudge."""
        now = int(time.time()) if now is None else int(now)
        exp_hi = now - max(1, int(after_days)) * 86400
        exp_lo = exp_hi - max(1, int(window_days)) * 86400
        cooldown_since = now - max(1, int(cooldown_days)) * 86400
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT p.user_id, p.chat_id, p.bundle_id, MAX(p.expires_at) AS last_exp
                FROM payments p
                LEFT JOIN users u ON u.user_id = p.user_id
                WHERE p.refunded_at IS NULL
                  AND COALESCE(u.is_blocked, 0) = 0
                GROUP BY p.user_id, p.chat_id, p.bundle_id
                HAVING last_exp <= ? AND last_exp >= ?
                ORDER BY last_exp ASC
                """,
                (exp_hi, exp_lo),
            ).fetchall()

            eligible: list[dict[str, Any]] = []
            seen_users: set[int] = set()
            for r in rows:
                uid = int(r["user_id"])
                if uid in seen_users:
                    continue
                bid = int(r["bundle_id"]) if r["bundle_id"] is not None else None
                cid = int(r["chat_id"])
                last_exp = int(r["last_exp"])
                target_key = f"bd:{bid}:{last_exp}" if bid is not None else f"ch:{cid}:{last_exp}"

                # Skip if user already got a win-back for this target or within cooldown window
                already = self._connection.execute(
                    """
                    SELECT 1 FROM user_nudges
                    WHERE user_id = ? AND kind = 'winback'
                      AND (target_key = ? OR sent_at >= ?)
                    LIMIT 1
                    """,
                    (uid, target_key, cooldown_since),
                ).fetchone()
                if already is not None:
                    continue

                if bid is not None:
                    bd = self.bundle(bid)
                    if not bd or not bd.enabled or not bd.prices or not bd.channel_ids:
                        continue
                    # Skip if user already has an active sub to any channel in the bundle
                    placeholders = ",".join("?" for _ in bd.channel_ids)
                    active = self._connection.execute(
                        f"SELECT 1 FROM subscriptions WHERE user_id = ? AND chat_id IN ({placeholders}) AND expires_at > ? LIMIT 1",
                        [uid, *bd.channel_ids, now],
                    ).fetchone()
                    if active is not None:
                        continue
                else:
                    ch = self.channel(cid)
                    if not ch or not ch.enabled or not ch.prices:
                        continue
                    active = self._connection.execute(
                        "SELECT 1 FROM subscriptions WHERE user_id = ? AND chat_id = ? AND expires_at > ? LIMIT 1",
                        (uid, cid, now),
                    ).fetchone()
                    if active is not None:
                        continue

                seen_users.add(uid)
                eligible.append(
                    {
                        "user_id": uid,
                        "chat_id": cid,
                        "bundle_id": bid,
                        "last_exp": last_exp,
                        "target_key": target_key,
                    }
                )
                if len(eligible) >= int(limit):
                    break
        return eligible

    def nudge_stats(self, days: int = 30, now: int | None = None) -> dict[str, int]:
        now = int(time.time()) if now is None else int(now)
        since = now - max(1, int(days)) * 86400
        with self._lock:
            checkout_sent = self._connection.execute(
                "SELECT COUNT(*) FROM user_nudges WHERE kind = 'checkout' AND sent_at >= ?", (since,)
            ).fetchone()[0]
            winback_sent = self._connection.execute(
                "SELECT COUNT(*) FROM user_nudges WHERE kind = 'winback' AND sent_at >= ?", (since,)
            ).fetchone()[0]
            converted = self._connection.execute(
                """
                SELECT COUNT(DISTINCT n.user_id)
                FROM user_nudges n
                JOIN payments p ON p.user_id = n.user_id
                WHERE n.sent_at >= ?
                  AND p.refunded_at IS NULL
                  AND p.paid_at >= n.sent_at
                  AND p.paid_at <= n.sent_at + 604800
                """,
                (since,),
            ).fetchone()[0]
        return {
            "checkout_sent": int(checkout_sent),
            "winback_sent": int(winback_sent),
            "converted": int(converted),
        }

    # ------------------------------------------------------------------
    # Online WAL-safe SQLite Backups
    # ------------------------------------------------------------------

    def backup_dir(self) -> Path | None:
        if self.path == ":memory:":
            return None
        return Path(self.path).parent / "backups"

    def local_backup_count(self) -> int:
        bdir = self.backup_dir()
        if bdir is None or not bdir.exists():
            return 0
        return len(list(bdir.glob("stars-access-*.sqlite3.gz")))

    def create_backup_snapshot(
        self, *, keep_local: int = 7, now: int | None = None
    ) -> tuple[str, bytes, int, Path | None]:
        """Create a consistent WAL-safe SQLite backup compressed with gzip.

        Returns ``(filename, gz_bytes, raw_sqlite_bytes_len, saved_local_path)``.
        """
        now = int(time.time()) if now is None else int(now)
        stamp = datetime.fromtimestamp(now, UTC).strftime("%Y%m%d-%H%M%S")
        filename = f"stars-access-{stamp}.sqlite3.gz"
        bdir = self.backup_dir()

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = Path(tmpdir) / "snapshot.sqlite3"
            with self._lock:
                dst = sqlite3.connect(str(tmp_db))
                try:
                    self._connection.backup(dst)
                finally:
                    dst.close()
            raw_bytes = tmp_db.read_bytes()

        gz_bytes = gzip.compress(raw_bytes, compresslevel=6)
        saved_path: Path | None = None
        if bdir is not None:
            bdir.mkdir(parents=True, exist_ok=True)
            saved_path = bdir / filename
            saved_path.write_bytes(gz_bytes)
            if os.name != "nt":
                os.chmod(saved_path, 0o600)
            keep = max(1, int(keep_local))
            archives = sorted(bdir.glob("stars-access-*.sqlite3.gz"), reverse=True)
            for old in archives[keep:]:
                old.unlink(missing_ok=True)

        return filename, gz_bytes, len(raw_bytes), saved_path

    # ------------------------------------------------------------------
    # Basic summary stats (kept backward-compatible)
    # ------------------------------------------------------------------

    def stats(self, now: int | None = None) -> dict[str, int]:
        now = int(time.time()) if now is None else int(now)
        with self._lock:
            payments = self._connection.execute(
                "SELECT COUNT(*) FROM payments WHERE refunded_at IS NULL"
            ).fetchone()[0]
            stars = self._connection.execute(
                "SELECT COALESCE(SUM(stars), 0) FROM payments WHERE refunded_at IS NULL"
            ).fetchone()[0]
            users = self._connection.execute(
                "SELECT COUNT(DISTINCT user_id) FROM payments WHERE refunded_at IS NULL"
            ).fetchone()[0]
            active = self._connection.execute(
                "SELECT COUNT(DISTINCT user_id) FROM subscriptions WHERE expires_at > ?", (now,)
            ).fetchone()[0]
        return {
            "payments": int(payments),
            "stars": int(stars),
            "users": int(users),
            "active": int(active),
        }
