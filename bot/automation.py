"""Background revenue automation (abandoned checkout & win-back nudges) and SQLite owner backups."""
from __future__ import annotations

import asyncio
import html
import logging
import secrets
import time
from collections.abc import Iterable
from contextlib import suppress
from typing import Any

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
)
from aiogram.types import BufferedInputFile, InlineKeyboardMarkup

from . import icons as ic
from .i18n import format_date, tr
from .owners import OwnerSpec, normalize_owner_ids
from .rich import make_button, send_rich_message, strip_tg_emoji_tags
from .store import Store
from .ui import resolve_screen, sys_button

LOGGER = logging.getLogger(__name__)


def _fmt_kb(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


class Automation:
    """Runs periodic win-back nudges and WAL-safe SQLite backups delivered to owners."""

    def __init__(self, bot: Bot, store: Store, owner_ids: OwnerSpec) -> None:
        self.bot = bot
        self.store = store
        self.owner_ids = normalize_owner_ids(owner_ids)

    async def tick(self, now: int | None = None) -> dict[str, Any]:
        """Run one background automation cycle (safe to call every few minutes)."""
        now = int(time.time()) if now is None else int(now)
        nudge_res: dict[str, int] = {"checkout": 0, "winback": 0, "failed": 0}
        backup_sent = False
        try:
            nudge_res = await self.run_nudges(now=now)
        except Exception:
            LOGGER.exception("Ошибка фоновой рассылки авто-дожимов")
        try:
            backup_sent = await self.maybe_run_backup(now=now)
        except Exception:
            LOGGER.exception("Ошибка фонового автобэкапа БД")
        return {"nudges": nudge_res, "backup_sent": backup_sent}

    # ------------------------------------------------------------------
    # SQLite Online Backups to Owners
    # ------------------------------------------------------------------

    async def send_backup(
        self,
        *,
        target_chat_ids: Iterable[int] | None = None,
        manual: bool = False,
        now: int | None = None,
    ) -> dict[str, Any]:
        """Create a consistent WAL-safe gzipped SQLite snapshot and send it to owner chat(s)."""
        now = int(time.time()) if now is None else int(now)
        keep_local = self.store.get_int_setting("backup_keep_local", 7)
        filename, gz_bytes, raw_len, saved_path = self.store.create_backup_snapshot(
            keep_local=keep_local, now=now
        )

        stats = self.store.stats(now=now)
        total_users = len(self.store.segment_user_ids("all", now=now))
        local_cnt = self.store.local_backup_count()
        badge = f"{ic.DOWNLOAD} <b>Ручной бэкап БД</b>" if manual else f"{ic.DOWNLOAD} <b>Автобэкап БД</b>"
        local_line = f"\nЛокальных копий на сервере: <b>{local_cnt}</b>" if saved_path is not None else ""
        caption = (
            f"{badge}\n\n"
            f"<blockquote>"
            f"Дата: <b>{format_date(now, 'ru')}</b>\n"
            f"Пользователей: <b>{total_users}</b> · Активных подписок: <b>{stats['active']}</b>\n"
            f"Оплат: <b>{stats['payments']}</b> · Выручка: <b>{stats['stars']} ⭐</b>\n"
            f"Размер: <b>{_fmt_kb(len(gz_bytes))}</b> (исх. {_fmt_kb(raw_len)})"
            f"{local_line}"
            f"</blockquote>"
        )

        targets = (
            sorted(normalize_owner_ids(target_chat_ids))
            if target_chat_ids is not None
            else sorted(self.owner_ids)
        )
        delivered = 0
        failed = 0
        for chat_id in targets:
            doc = BufferedInputFile(gz_bytes, filename=filename)
            try:
                await self.bot.send_document(chat_id, doc, caption=caption, parse_mode="HTML")
                delivered += 1
            except TelegramBadRequest:
                try:
                    fallback_doc = BufferedInputFile(gz_bytes, filename=filename)
                    await self.bot.send_document(
                        chat_id, fallback_doc, caption=strip_tg_emoji_tags(caption), parse_mode="HTML"
                    )
                    delivered += 1
                except TelegramAPIError:
                    failed += 1
            except TelegramAPIError:
                failed += 1

        self.store.set_setting("backup_last_at", str(now))
        return {
            "filename": filename,
            "raw_bytes": raw_len,
            "gz_bytes": len(gz_bytes),
            "delivered": delivered,
            "failed": failed,
            "saved_path": str(saved_path) if saved_path else None,
        }

    async def maybe_run_backup(self, now: int | None = None) -> bool:
        """Send a scheduled backup if auto-backup is enabled and the configured interval has elapsed."""
        now = int(time.time()) if now is None else int(now)
        if not self.owner_ids or not self.store.get_bool_setting("backup_enabled", True):
            return False
        last_at = self.store.get_int_setting("backup_last_at", 0)
        if last_at <= 0:
            # First run: arm schedule without spamming an empty DB backup immediately on boot.
            self.store.set_setting("backup_last_at", str(now))
            return False
        interval_hours = max(1, self.store.get_int_setting("backup_interval_hours", 24))
        if now - last_at < interval_hours * 3600:
            return False
        res = await self.send_backup(manual=False, now=now)
        LOGGER.info(
            "Scheduled DB backup %s sent to %d/%d owner(s)",
            res["filename"],
            res["delivered"],
            res["delivered"] + res["failed"],
        )
        return True

    # ------------------------------------------------------------------
    # Abandoned Checkout & Churned Win-Back Nudges
    # ------------------------------------------------------------------

    def _issue_nudge_promo(
        self,
        *,
        prefix: str,
        user_id: int,
        discount_pct: int,
        ttl_hours: int,
        target_type: str,
        target_id: int,
        now: int,
    ) -> str | None:
        if discount_pct <= 0:
            return None
        for _ in range(3):
            code = f"{prefix}{secrets.token_hex(3).upper()}"
            try:
                self.store.create_promo(
                    code,
                    "percent",
                    min(50, int(discount_pct)),
                    max_uses=1,
                    expires_at=now + int(ttl_hours) * 3600,
                    target_type=target_type,
                    target_id=target_id,
                    is_system=True,
                )
                self.store.set_user_promo(user_id, code)
                return code
            except ValueError:
                continue
        return None

    async def run_nudges(self, now: int | None = None) -> dict[str, int]:
        """Deliver due abandoned-checkout and expired-subscriber win-back nudges."""
        now = int(time.time()) if now is None else int(now)
        counts = {"checkout": 0, "winback": 0, "failed": 0}

        if self.store.get_bool_setting("nudge_checkout_enabled", True):
            delay_min = max(15, self.store.get_int_setting("nudge_checkout_delay_min", 120))
            discount_pct = max(0, min(50, self.store.get_int_setting("nudge_checkout_discount", 0)))
            due_orders = self.store.due_abandoned_checkouts(delay_min * 60, now=now, limit=20)
            for item in due_orders:
                uid = item["user_id"]
                bid = item["bundle_id"]
                cid = item["chat_id"]
                lang = self.store.user_lang(uid)

                if bid is not None:
                    bd = self.store.bundle(bid)
                    if not bd:
                        continue
                    title = self.store.resolve_bundle_view(bd, lang)[0]
                    target_type, target_id, target_cb = "bundle", bid, f"ui:bundle:{bid}"
                else:
                    ch = self.store.channel(cid)
                    if not ch:
                        continue
                    title = self.store.resolve_channel_view(ch, lang)[0]
                    target_type, target_id, target_cb = "channel", cid, f"ui:channel:{cid}"

                promo_code = self._issue_nudge_promo(
                    prefix="WB",
                    user_id=uid,
                    discount_pct=discount_pct,
                    ttl_hours=24,
                    target_type=target_type,
                    target_id=target_id,
                    now=now,
                )
                if not self.store.record_nudge(
                    uid, "checkout", item["payload"], promo_code=promo_code, now=now
                ):
                    if promo_code:
                        self.store.delete_promo(promo_code)
                    continue

                promo_note = (
                    tr(lang, "nudge_promo_note", percent=discount_pct, code=promo_code, hours=24)
                    if promo_code
                    else ""
                )
                text, mtype, mfid = resolve_screen(
                    self.store,
                    "nudge_checkout",
                    lang,
                    title=html.escape(title),
                    days=item["days"],
                    stars=item["stars"],
                    promo_note=promo_note,
                )
                markup = InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            make_button(
                                tr(lang, "nudge_cta_checkout"),
                                icon=ic.STAR_SPARKLE,
                                callback_data=target_cb,
                                style="success",
                            )
                        ]
                    ]
                )
                try:
                    await send_rich_message(
                        self.bot, uid, text, media_type=mtype, media_file_id=mfid, reply_markup=markup
                    )
                    self.store.log_event(uid, "nudge_checkout", target_id=target_id, meta=promo_code, now=now)
                    counts["checkout"] += 1
                except TelegramForbiddenError:
                    self.store.set_user_blocked(uid, True)
                    counts["failed"] += 1
                except TelegramAPIError:
                    counts["failed"] += 1
                with suppress(Exception):
                    await asyncio.sleep(0.05)

        if self.store.get_bool_setting("nudge_winback_enabled", True):
            after_days = max(1, self.store.get_int_setting("nudge_winback_days", 3))
            discount_pct = max(0, min(50, self.store.get_int_setting("nudge_winback_discount", 10)))
            due_wb = self.store.due_winback_subscribers(after_days, now=now, limit=20)
            for item in due_wb:
                uid = item["user_id"]
                bid = item["bundle_id"]
                cid = item["chat_id"]
                lang = self.store.user_lang(uid)

                if bid is not None:
                    bd = self.store.bundle(bid)
                    if not bd:
                        continue
                    title = self.store.resolve_bundle_view(bd, lang)[0]
                    target_type, target_id, target_cb = "bundle", bid, f"ui:bundle:{bid}"
                else:
                    ch = self.store.channel(cid)
                    if not ch:
                        continue
                    title = self.store.resolve_channel_view(ch, lang)[0]
                    target_type, target_id, target_cb = "channel", cid, f"ui:channel:{cid}"

                promo_code = self._issue_nudge_promo(
                    prefix="BACK",
                    user_id=uid,
                    discount_pct=discount_pct,
                    ttl_hours=48,
                    target_type=target_type,
                    target_id=target_id,
                    now=now,
                )
                if not self.store.record_nudge(
                    uid, "winback", item["target_key"], promo_code=promo_code, now=now
                ):
                    if promo_code:
                        self.store.delete_promo(promo_code)
                    continue

                promo_note = (
                    tr(lang, "nudge_promo_note", percent=discount_pct, code=promo_code, hours=48)
                    if promo_code
                    else ""
                )
                text, mtype, mfid = resolve_screen(
                    self.store,
                    "nudge_winback",
                    lang,
                    title=html.escape(title),
                    promo_note=promo_note,
                )
                markup = InlineKeyboardMarkup(
                    inline_keyboard=[[sys_button(self.store, "renew", lang, callback_data=target_cb)]]
                )
                try:
                    await send_rich_message(
                        self.bot, uid, text, media_type=mtype, media_file_id=mfid, reply_markup=markup
                    )
                    self.store.log_event(uid, "nudge_winback", target_id=target_id, meta=promo_code, now=now)
                    counts["winback"] += 1
                except TelegramForbiddenError:
                    self.store.set_user_blocked(uid, True)
                    counts["failed"] += 1
                except TelegramAPIError:
                    counts["failed"] += 1
                with suppress(Exception):
                    await asyncio.sleep(0.05)

        return counts
