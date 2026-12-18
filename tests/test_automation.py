"""Tests for automated win-back nudges and WAL-safe SQLite backups to owner chats."""
from __future__ import annotations

import asyncio
import gzip
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.methods import SendDocument, SendMessage

from bot.admin_ops import _backup_view, _nudges_view
from bot.automation import Automation
from bot.store import Store


class _FakeAutomationBot:
    def __init__(self, *, blocked_ids: set[int] | None = None, reject_doc_emoji: bool = False) -> None:
        self.blocked_ids = set(blocked_ids or set())
        self.reject_doc_emoji = reject_doc_emoji
        self.messages: list[dict[str, Any]] = []
        self.documents: list[dict[str, Any]] = []

    async def send_message(self, chat_id: int, text: str, **kwargs: Any) -> Any:
        if int(chat_id) in self.blocked_ids:
            raise TelegramForbiddenError(
                method=SendMessage(chat_id=chat_id, text=text),
                message="Forbidden: bot was blocked by the user",
            )
        self.messages.append({"chat_id": int(chat_id), "text": text, **kwargs})
        return SimpleNamespace(message_id=len(self.messages))

    async def send_photo(self, chat_id: int, photo: str, **kwargs: Any) -> Any:
        return await self.send_message(chat_id, kwargs.get("caption", ""), photo=photo, **kwargs)

    async def send_video(self, chat_id: int, video: str, **kwargs: Any) -> Any:
        return await self.send_message(chat_id, kwargs.get("caption", ""), video=video, **kwargs)

    async def send_animation(self, chat_id: int, animation: str, **kwargs: Any) -> Any:
        return await self.send_message(chat_id, kwargs.get("caption", ""), animation=animation, **kwargs)

    async def send_document(self, chat_id: int, document: Any, **kwargs: Any) -> Any:
        if int(chat_id) in self.blocked_ids:
            raise TelegramForbiddenError(
                method=SendDocument(chat_id=chat_id, document="x"),
                message="Forbidden: bot was blocked by the user",
            )
        caption = kwargs.get("caption", "")
        if self.reject_doc_emoji and "<tg-emoji" in caption:
            raise TelegramBadRequest(
                method=SendDocument(chat_id=chat_id, document="x"),
                message="Bad Request: CUSTOM_EMOJI_INVALID",
            )
        self.documents.append({"chat_id": int(chat_id), "document": document, **kwargs})
        return SimpleNamespace(message_id=len(self.documents))


def test_abandoned_checkout_nudge_discount_dedup_and_blocked(tmp_path: Path) -> None:
    store = Store(tmp_path / "nudges.sqlite3")
    now = 1_750_000_000
    store.add_channel(-1001, "Alpha Signals")
    store.update_channel(-1001, prices={30: 150}, enabled=True)
    store.set_channel_locale(-1001, "id", title="Sinyal Alpha")

    # User 10 (id): unpaid pending order 3h old -> eligible!
    store.record_user(10, "u10", "Budi", language_code="id")
    store.create_order("ord_10", 10, -1001, 30, 150)
    with store._tx() as conn:
        conn.execute("UPDATE orders SET created_at = ? WHERE payload = 'ord_10'", (now - 3 * 3600,))

    # User 11 (en): pending order only 30 min old (< 120 min delay) -> NOT eligible yet
    store.record_user(11, "u11", "Eve", language_code="en")
    store.create_order("ord_11", 11, -1001, 30, 150)
    with store._tx() as conn:
        conn.execute("UPDATE orders SET created_at = ? WHERE payload = 'ord_11'", (now - 1800,))

    # User 12 (en): pending order 3h old, BUT paid later -> NOT eligible
    store.record_user(12, "u12", "Paid", language_code="en")
    store.create_order("ord_12", 12, -1001, 30, 150)
    with store._tx() as conn:
        conn.execute("UPDATE orders SET created_at = ? WHERE payload = 'ord_12'", (now - 3 * 3600,))
    store.activate_subscription(
        user_id=12, chat_id=-1001, days=30, stars=150, telegram_charge_id="chg_12", now=now - 1000
    )

    # User 13 (ar): pending order 3h old, blocked bot -> marked is_blocked=1
    store.record_user(13, "u13", "Omar", language_code="ar")
    store.create_order("ord_13", 13, -1001, 30, 150)
    with store._tx() as conn:
        conn.execute("UPDATE orders SET created_at = ? WHERE payload = 'ord_13'", (now - 3 * 3600,))

    # Enable 15% checkout bonus discount
    store.set_setting("nudge_checkout_discount", "15")

    bot = _FakeAutomationBot(blocked_ids={13})
    auto = Automation(bot, store, {1001, 2002})
    res = asyncio.run(auto.run_nudges(now=now))
    assert res == {"checkout": 1, "winback": 0, "failed": 1}

    # User 10 received Indonesian nudge with personal 15% WB* promo auto-applied and CTA to ui:channel:-1001
    assert len(bot.messages) == 1
    msg = bot.messages[0]
    assert msg["chat_id"] == 10
    assert "Sinyal Alpha" in msg["text"]
    assert "15%" in msg["text"]
    assert msg["reply_markup"].inline_keyboard[0][0].callback_data == "ui:channel:-1001"

    u10 = store.user(10)
    assert u10 is not None and u10.active_promo and u10.active_promo.startswith("WB")
    promo = store.promo(u10.active_promo)
    assert promo is not None and promo.is_system is True and promo.value == 15 and promo.max_uses == 1

    # Blocked user 13 was automatically marked is_blocked=True
    assert store.user(13).is_blocked is True

    # Running a second sweep does NOT duplicate nudges!
    res2 = asyncio.run(auto.run_nudges(now=now + 300))
    assert res2 == {"checkout": 0, "winback": 0, "failed": 0}

    # If user 10 converts after nudge, nudge_stats counts the conversion!
    store.activate_subscription(
        user_id=10, chat_id=-1001, days=30, stars=128, telegram_charge_id="chg_10_wb", now=now + 600
    )
    nst = store.nudge_stats(30, now=now + 700)
    assert nst["checkout_sent"] == 2  # recorded for 10 and 13
    assert nst["converted"] == 1
    store.close()


def test_winback_expired_subscriber_nudge_and_bundle_support(tmp_path: Path) -> None:
    store = Store(tmp_path / "winback.sqlite3")
    now = 1_760_000_000
    store.add_channel(-1002, "Pro Club")
    store.update_channel(-1002, prices={30: 200}, enabled=True)
    store.set_channel_locale(-1002, "ar", title="نادي برو")

    # User 20 (ar): subscription expired 4 days ago (eligible when winback_days=3)
    store.record_user(20, "u20", "Zaid", language_code="ar")
    store.activate_subscription(
        user_id=20, chat_id=-1002, days=7, stars=100, telegram_charge_id="chg_20", now=now - 11 * 86400
    )
    # Simulate background sweeper removing expired row from subscriptions table
    store.revoke_subscription(20, -1002)

    # User 21 (en): still active -> MUST NOT receive win-back
    store.record_user(21, "u21", "Active", language_code="en")
    store.activate_subscription(
        user_id=21, chat_id=-1002, days=30, stars=200, telegram_charge_id="chg_21", now=now - 2 * 86400
    )

    # User 22 (en): expired 20 days ago (outside 7d window after 3d) -> NOT flooded
    store.record_user(22, "u22", "Ancient", language_code="en")
    store.activate_subscription(
        user_id=22, chat_id=-1002, days=7, stars=100, telegram_charge_id="chg_22", now=now - 30 * 86400
    )
    store.revoke_subscription(22, -1002)

    bot = _FakeAutomationBot()
    auto = Automation(bot, store, {1001})
    res = asyncio.run(auto.run_nudges(now=now))
    assert res == {"checkout": 0, "winback": 1, "failed": 0}
    assert len(bot.messages) == 1
    msg = bot.messages[0]
    assert msg["chat_id"] == 20
    assert "نادي برو" in msg["text"]
    assert "10%" in msg["text"]
    assert msg["reply_markup"].inline_keyboard[0][0].callback_data == "ui:channel:-1002"

    u20 = store.user(20)
    assert u20 is not None and u20.active_promo and u20.active_promo.startswith("BACK")

    # Second run does not double-send
    assert asyncio.run(auto.run_nudges(now=now + 600)) == {"checkout": 0, "winback": 0, "failed": 0}
    store.close()


def test_sqlite_online_backup_integrity_rotation_and_owner_delivery(tmp_path: Path) -> None:
    db_path = tmp_path / "bot.sqlite3"
    store = Store(db_path)
    store.add_channel(-1009, "Backup VIP")
    store.update_channel(-1009, prices={30: 150}, enabled=True)
    store.record_user(500, "alice", "Alice", language_code="en")
    store.activate_subscription(
        user_id=500, chat_id=-1009, days=30, stars=150, telegram_charge_id="chg_bkp_1", now=1_760_000_000
    )

    # Test schedule arming on first boot (backup_last_at == 0) -> arms without spamming
    bot = _FakeAutomationBot(reject_doc_emoji=True)
    auto = Automation(bot, store, {1001, 2002})
    t0 = 1_760_000_100
    assert asyncio.run(auto.maybe_run_backup(now=t0)) is False
    assert store.get_int_setting("backup_last_at", 0) == t0
    assert bot.documents == []

    # Before 24h elapsed -> skips
    assert asyncio.run(auto.maybe_run_backup(now=t0 + 10 * 3600)) is False

    # After 24h elapsed -> sends gzipped backup to BOTH owners (and tests custom_emoji caption fallback!)
    t1 = t0 + 24 * 3600 + 10
    assert asyncio.run(auto.maybe_run_backup(now=t1)) is True
    assert [d["chat_id"] for d in bot.documents] == [1001, 2002]
    doc_file = bot.documents[0]["document"]
    assert doc_file.filename.endswith(".sqlite3.gz")
    assert "<tg-emoji" not in bot.documents[0]["caption"]
    assert "Автобэкап БД" in bot.documents[0]["caption"]

    # Decompress snapshot and verify it is a valid SQLite DB with ALL real data!
    raw_sqlite = gzip.decompress(doc_file.data)
    restored_path = tmp_path / "restored.sqlite3"
    restored_path.write_bytes(raw_sqlite)
    conn = sqlite3.connect(str(restored_path))
    ch_row = conn.execute("SELECT title FROM channels WHERE chat_id = -1009").fetchone()
    pay_row = conn.execute("SELECT stars FROM payments WHERE telegram_charge_id = 'chg_bkp_1'").fetchone()
    conn.close()
    assert ch_row == ("Backup VIP",)
    assert pay_row == (150,)

    # Verify rolling local backup retention (keep_local=2)
    store.set_setting("backup_keep_local", "2")
    for offset in (60, 120, 180):
        asyncio.run(auto.send_backup(target_chat_ids=[1001], manual=True, now=t1 + offset))
    assert store.local_backup_count() == 2

    # Admin views render cleanly with valid callback lengths
    for text, kb in (_nudges_view(store), _backup_view(store, owner_count=2)):
        assert text
        for row in kb.inline_keyboard:
            for btn in row:
                if btn.callback_data:
                    assert len(btn.callback_data.encode("utf-8")) <= 64
    store.close()


def test_e2e_admin_nudges_and_backup_menus() -> None:
    """Full Dispatcher E2E test of /admin -> Авто-дожимы & Бэкап БД + non-owner isolation."""
    from tests.test_e2e_admin_security import (
        NON_OWNER,
        OWNER_1,
        OWNER_2,
        BotHarness,
        all_callbacks,
    )

    async def _run() -> None:
        h = BotHarness()
        try:
            # Non-owner blocked from nudge & backup endpoints
            for cb in ("adm:ndg:menu", "adm:ndg:tog:checkout", "adm:bkp:menu", "adm:bkp:now", "adm:bkp:all"):
                h.session.clear()
                await h.click(NON_OWNER, cb)
                assert h.session.calls == []

            # Owner 1 opens /admin and sees both new buttons
            await h.send_message(OWNER_1, "/admin")
            _, panel_kb = h.last_view(OWNER_1)
            cbs = all_callbacks(panel_kb)
            assert "adm:ndg:menu" in cbs and "adm:bkp:menu" in cbs

            # Configure nudges via inline buttons
            await h.click(OWNER_1, "adm:ndg:menu")
            await h.click(OWNER_1, "adm:ndg:cdelay:30")
            assert h.store.get_int_setting("nudge_checkout_delay_min") == 30
            await h.click(OWNER_1, "adm:ndg:cdisc:15")
            assert h.store.get_int_setting("nudge_checkout_discount") == 15
            await h.click(OWNER_1, "adm:ndg:wdelay:7")
            assert h.store.get_int_setting("nudge_winback_days") == 7
            await h.click(OWNER_1, "adm:ndg:wdisc:20")
            assert h.store.get_int_setting("nudge_winback_discount") == 20
            await h.click(OWNER_1, "adm:ndg:tog:checkout")
            assert h.store.get_bool_setting("nudge_checkout_enabled") is False

            # Configure backup & trigger manual backup (single owner & all owners)
            await h.click(OWNER_1, "adm:bkp:menu")
            await h.click(OWNER_1, "adm:bkp:int:12")
            assert h.store.get_int_setting("backup_interval_hours") == 12
            await h.click(OWNER_1, "adm:bkp:tog")
            assert h.store.get_bool_setting("backup_enabled") is False
            await h.click(OWNER_1, "adm:bkp:tog")
            assert h.store.get_bool_setting("backup_enabled") is True

            h.session.clear()
            await h.click(OWNER_1, "adm:bkp:now")
            docs_single = h.session.calls_of(SendDocument)
            assert len(docs_single) == 1 and int(docs_single[0].chat_id) == OWNER_1

            h.session.clear()
            await h.click(OWNER_1, "adm:bkp:all")
            docs_all = h.session.calls_of(SendDocument)
            assert sorted(int(d.chat_id) for d in docs_all) == [OWNER_1, OWNER_2]
        finally:
            await h.close()

    asyncio.run(_run())
