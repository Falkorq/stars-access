"""Telegram channel access management.

The bot creates short-lived, per-user join-request links. Telegram sends join
requests to the bot, which approves only requests with a matching link marker
and an active subscription in the store.
"""

# Network calls intentionally use a defensive catch-all so one unavailable
# channel cannot stop the background access sweep.
# ruff: noqa: BLE001, S110

from __future__ import annotations

import asyncio
import html
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from aiogram import Bot, Router
from aiogram.types import ChatJoinRequest, InlineKeyboardButton, InlineKeyboardMarkup

from .i18n import DEFAULT_LANG, format_date, tr
from .owners import OwnerSpec, normalize_owner_ids
from .rich import send_rich_message
from .store import Store, Subscription
from .ui import resolve_screen, sys_button

_LINK_PREFIX = "sa"
_LINK_TTL_SECONDS = 15 * 60
_REMINDER_WINDOW_SECONDS = 24 * 60 * 60


def _error_text(exc: Exception) -> str:
    text = str(exc).strip()
    return text or exc.__class__.__name__


def _make_link_name(chat_id: int, user_id: int) -> str:
    # Invite-link names are limited by Telegram to 32 characters.
    return f"{_LINK_PREFIX}:{abs(int(chat_id))}:{int(user_id)}:{secrets.token_hex(2)}"[:32]


def _parse_link_name(name: str | None) -> tuple[int, int] | None:
    if not name or not name.startswith(f"{_LINK_PREFIX}:"):
        return None
    parts = name.split(":")
    if len(parts) != 4:
        return None
    try:
        raw_chat = int(parts[1])
        user_id = int(parts[2])
    except (TypeError, ValueError):
        return None
    if raw_chat <= 0 or user_id <= 0 or not parts[3]:
        return None
    return -raw_chat, user_id


async def inspect_channel(bot: Bot, chat_id: int) -> str:
    """Validate that chat_id is a private channel administered by the bot."""
    try:
        chat = await bot.get_chat(chat_id)
    except Exception as exc:
        raise ValueError(f"Не удалось получить канал: {_error_text(exc)}") from exc

    if getattr(chat, "type", None) != "channel":
        raise ValueError("Нужен именно канал Telegram, а не группа или личный чат.")
    if getattr(chat, "username", None):
        raise ValueError("Канал должен быть приватным (без публичного username).")

    try:
        me = await bot.get_me()
        member = await bot.get_chat_member(chat_id, me.id)
    except Exception as exc:
        raise ValueError(f"Не удалось проверить права бота: {_error_text(exc)}") from exc

    status = getattr(member, "status", None)
    if status not in {"administrator", "creator"}:
        raise ValueError("Добавьте бота администратором канала.")
    if status == "administrator":
        if not bool(getattr(member, "can_invite_users", False)):
            raise ValueError("Боту нужно право приглашать пользователей.")
        if not bool(getattr(member, "can_restrict_members", False)):
            raise ValueError("Боту нужно право блокировать участников.")
    return str(getattr(chat, "title", "Без названия"))


class Access:
    """Create links, process join requests, and remove expired members."""

    def __init__(self, bot: Bot, store: Store, owner_ids: OwnerSpec):
        self.bot = bot
        self.store = store
        self.owner_ids = normalize_owner_ids(owner_ids)
        self.owner_id = min(self.owner_ids, default=0)
        self.router = Router(name="stars-access-access")
        self.router.chat_join_request.register(self._on_join_request)
        self._locks: dict[tuple[int, int], asyncio.Lock] = {}

    def _lock_for(self, user_id: int, chat_id: int) -> asyncio.Lock:
        key = (int(user_id), int(chat_id))
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    def _user_lang(self, user_id: int) -> str:
        fn = getattr(self.store, "user_lang", None)
        if callable(fn):
            return str(fn(user_id))
        return DEFAULT_LANG

    def _channel_title(self, chat_id: int, lang: str) -> str:
        ch = self.store.channel(chat_id)
        if ch is None:
            return str(chat_id)
        resolver = getattr(self.store, "resolve_channel_view", None)
        if callable(resolver):
            title, _, _, _ = resolver(ch, lang)
            return title
        return str(getattr(ch, "title", chat_id))

    async def _send_custom_screen(
        self,
        user_id: int,
        screen_key: str,
        lang: str,
        *,
        markup: InlineKeyboardMarkup | None = None,
        fallback_text: str = "",
        **placeholders: Any,
    ) -> None:
        if hasattr(self.store, "screen") and hasattr(self.store, "default_lang"):
            text, mtype, mfid = resolve_screen(self.store, screen_key, lang, **placeholders)
            if hasattr(self.bot, "send_photo"):
                await send_rich_message(
                    self.bot,
                    user_id,
                    text,
                    media_type=mtype,
                    media_file_id=mfid,
                    reply_markup=markup,
                )
                return
            await self.bot.send_message(user_id, text, parse_mode="HTML", reply_markup=markup)
        else:
            await self.bot.send_message(user_id, fallback_text, reply_markup=markup)

    async def invite(self, user_id: int, chat_id: int) -> str:
        """Create a one-user join-request link for an active subscription."""
        user_id, chat_id = int(user_id), int(chat_id)
        lang = self._user_lang(user_id)
        channel = self.store.channel(chat_id)
        if channel is None:
            raise ValueError(tr(lang, "channel_not_found"))
        now = int(time.time())
        async with self._lock_for(user_id, chat_id):
            sub = self.store.subscription(user_id, chat_id)
            if sub is None or int(sub.expires_at) <= now:
                raise ValueError(tr(lang, "sub_not_active"))
            try:
                link = await self.bot.create_chat_invite_link(
                    chat_id=chat_id,
                    name=_make_link_name(chat_id, user_id),
                    expire_date=datetime.now(UTC) + timedelta(seconds=_LINK_TTL_SECONDS),
                    creates_join_request=True,
                )
            except Exception as exc:
                raise ValueError(tr(lang, "link_create_failed", error=_error_text(exc))) from exc
        return str(link.invite_link)

    async def _on_join_request(self, request: ChatJoinRequest) -> None:
        """Approve only matching, paid links and ignore other requests."""
        marker = _parse_link_name(getattr(request.invite_link, "name", None))
        if marker is None:
            return
        marker_chat_id, marker_user_id = marker
        chat_id = int(request.chat.id)
        user_id = int(request.from_user.id)
        if marker_chat_id != chat_id or marker_user_id != user_id:
            return
        channel = self.store.channel(chat_id)
        if channel is None:
            try:
                await self.bot.decline_chat_join_request(chat_id, user_id)
            except Exception:
                pass
            return
        sub = self.store.subscription(user_id, chat_id)
        active = sub is not None and int(sub.expires_at) > int(time.time())
        try:
            if active:
                await self.bot.approve_chat_join_request(chat_id, user_id)
                logger_fn = getattr(self.store, "log_event", None)
                if callable(logger_fn):
                    logger_fn(user_id, "joined", target_id=chat_id)
            else:
                await self.bot.decline_chat_join_request(chat_id, user_id)
                lang = self._user_lang(user_id)
                title = html.escape(self._channel_title(chat_id, lang))
                await self._send_custom_screen(
                    user_id,
                    "join_declined",
                    lang,
                    fallback_text="Подписка неактивна или закончилась. Оформите продление в боте.",
                    title=title,
                )
        except Exception:
            return

    @staticmethod
    def _member_status(member: Any) -> str | None:
        return getattr(member, "status", None)

    async def revoke_member(self, user_id: int, chat_id: int) -> bool:
        """Immediately remove a user from a channel (used by admin manual revoke/refund)."""
        user_id, chat_id = int(user_id), int(chat_id)
        if user_id in self.owner_ids:
            return False
        try:
            member = await self.bot.get_chat_member(chat_id, user_id)
            status = self._member_status(member)
            if status in {"administrator", "creator", "left", "kicked"}:
                return status in {"left", "kicked"}
            await self.bot.ban_chat_member(
                chat_id,
                user_id,
                until_date=int(time.time()) + 60,
                revoke_messages=False,
            )
            await self.bot.unban_chat_member(chat_id, user_id, only_if_banned=False)
            return True
        except Exception:
            return False

    async def _remove_expired(self, item: Subscription, now: int) -> None:
        current = self.store.subscription(item.user_id, item.chat_id)
        if current is None or int(current.expires_at) != int(item.expires_at) or int(current.expires_at) > now:
            return
        try:
            member = await self.bot.get_chat_member(item.chat_id, item.user_id)
        except Exception:
            return
        status = self._member_status(member)
        if item.user_id in self.owner_ids or status in {"administrator", "creator"}:
            return
        if status in {"left", "kicked"}:
            self.store.mark_removed(item)
            return
        if status not in {"member", "restricted"}:
            return
        current = self.store.subscription(item.user_id, item.chat_id)
        if current is None or int(current.expires_at) != int(item.expires_at) or int(current.expires_at) > int(time.time()):
            return
        try:
            await self.bot.ban_chat_member(
                item.chat_id,
                item.user_id,
                until_date=int(time.time()) + 60,
                revoke_messages=False,
            )
            await self.bot.unban_chat_member(item.chat_id, item.user_id, only_if_banned=False)
        except Exception:
            return
        self.store.mark_removed(item)

        get_bool = getattr(self.store, "get_bool_setting", None)
        if callable(get_bool) and get_bool("notify_expired_user", True):
            lang = self._user_lang(item.user_id)
            title = html.escape(self._channel_title(item.chat_id, lang))
            markup = self._renew_markup(item.chat_id, lang)
            try:
                await self._send_custom_screen(
                    item.user_id,
                    "expired_notice",
                    lang,
                    markup=markup,
                    fallback_text=f"Срок подписки на {title} истёк.",
                    title=title,
                )
            except Exception:
                pass

    def _renew_markup(self, chat_id: int, lang: str) -> InlineKeyboardMarkup:
        if hasattr(self.store, "button") and hasattr(self.store, "default_lang"):
            btn = sys_button(self.store, "renew", lang, callback_data=f"ui:channel:{chat_id}")
        else:
            btn = InlineKeyboardButton(text="Продлить подписку", callback_data=f"ui:channel:{chat_id}")
        return InlineKeyboardMarkup(inline_keyboard=[[btn]])

    async def _send_reminder(self, item: Subscription, now: int) -> None:
        current = self.store.subscription(item.user_id, item.chat_id)
        if current is None or int(current.expires_at) != int(item.expires_at) or int(current.expires_at) <= now:
            return
        days_left = max(1, (int(item.expires_at) - now + 86399) // 86400)
        lang = self._user_lang(item.user_id)
        title = html.escape(self._channel_title(item.chat_id, lang))
        expires_str = format_date(int(item.expires_at), lang)
        markup = self._renew_markup(item.chat_id, lang)
        try:
            await self._send_custom_screen(
                item.user_id,
                "reminder",
                lang,
                markup=markup,
                fallback_text=f"Подписка на канал закончится примерно через {days_left} дн. Продлите доступ заранее.",
                title=title,
                days_left=days_left,
                expires_at=expires_str,
            )
        except Exception:
            return
        self.store.mark_reminded(item)

    async def sweep(self) -> None:
        """Remove expired members and send one reminder before expiry."""
        now = int(time.time())
        expired = list(self.store.expired(now))
        reminders = list(self.store.due_reminders(now))
        for item in expired:
            await self._remove_expired(item, now)
        for item in reminders:
            if int(item.expires_at) - now <= _REMINDER_WINDOW_SECONDS:
                await self._send_reminder(item, now)
