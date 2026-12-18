"""Comprehensive async end-to-end test suite for customer flows, Telegram Stars
payments, promos, referrals, access control, join requests, background sweep,
rich rendering fallbacks, and malformed callback resilience.

Drives the REAL aiogram ``Dispatcher`` (via ``dp.feed_update``) wired with the
exact production routers (``access``, ``payments``, ``admin``, ``user``) and a
real ``aiogram.Bot`` backed by a ``BaseSession`` subclass so every Bot API call
executes through aiogram's real request serialization and Pydantic response
deserialization.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import time
from collections.abc import AsyncGenerator, Callable, Coroutine
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.methods import (
    AnswerCallbackQuery,
    AnswerPreCheckoutQuery,
    ApproveChatJoinRequest,
    BanChatMember,
    CreateChatInviteLink,
    DeclineChatJoinRequest,
    DeleteMessage,
    EditMessageMedia,
    EditMessageText,
    GetChat,
    GetChatMember,
    GetMe,
    SendAnimation,
    SendInvoice,
    SendMessage,
    SendPhoto,
    SendVideo,
    TelegramMethod,
    UnbanChatMember,
)
from aiogram.methods.base import TelegramType
from aiogram.types import (
    CallbackQuery,
    Chat,
    ChatInviteLink,
    ChatJoinRequest,
    InlineKeyboardMarkup,
    InputMediaAnimation,
    InputMediaPhoto,
    InputMediaVideo,
    Message,
    PreCheckoutQuery,
    SuccessfulPayment,
    Update,
    User,
)

from bot.access import Access
from bot.admin import build_admin_router
from bot.i18n import DEFAULT_BUTTONS, DEFAULT_SCREENS, LANGUAGE_NAMES, LANGUAGES, tr
from bot.payments import build_payment_router
from bot.rich import send_rich_message, strip_tg_emoji_tags, visible_len
from bot.store import Store
from bot.ui import CATALOG, HELP, MY_SUBSCRIPTIONS
from bot.user import build_user_router

BOT_ID = 999_000
BOT_USERNAME = "stars_access_test_bot"
DEFAULT_OWNERS = frozenset({9001, 9002})

_ALLOWED_TG_HTML_TAGS = frozenset(
    {
        "b",
        "strong",
        "i",
        "em",
        "u",
        "ins",
        "s",
        "strike",
        "del",
        "span",
        "tg-spoiler",
        "a",
        "tg-emoji",
        "code",
        "pre",
        "blockquote",
    }
)


def _async_test(fn: Callable[..., Coroutine[Any, Any, None]]) -> Callable[..., None]:
    """Run an async test function cleanly without requiring pytest-asyncio."""

    def wrapper(*args: Any, **kwargs: Any) -> None:
        asyncio.run(fn(*args, **kwargs))

    wrapper.__name__ = fn.__name__
    wrapper.__qualname__ = fn.__qualname__
    wrapper.__doc__ = fn.__doc__
    wrapper.__signature__ = inspect.signature(fn)  # type: ignore[attr-defined]
    return wrapper


# ---------------------------------------------------------------------------
# Telegram HTML & Keyboard Validators
# ---------------------------------------------------------------------------


class _TelegramHTMLValidator(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.stack: list[str] = []
        self.errors: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _ALLOWED_TG_HTML_TAGS:
            self.errors.append(f"Unsupported Telegram HTML tag <{tag}>")
        self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"Mismatched closing tag </{tag}> with open stack {self.stack}")
            return
        self.stack.pop()


def assert_valid_telegram_html(text: str) -> None:
    validator = _TelegramHTMLValidator()
    validator.feed(text)
    validator.close()
    assert not validator.errors, f"Invalid Telegram HTML: {validator.errors}\nText:\n{text}"
    assert not validator.stack, f"Unclosed Telegram HTML tags {validator.stack}\nText:\n{text}"


def assert_valid_markup(markup: InlineKeyboardMarkup | None) -> None:
    if markup is None:
        return
    for row in markup.inline_keyboard:
        for btn in row:
            if btn.callback_data is not None:
                raw_len = len(btn.callback_data.encode("utf-8"))
                assert raw_len <= 64, f"callback_data exceeds 64 bytes ({raw_len}): {btn.callback_data!r}"


def _all_buttons(markup: InlineKeyboardMarkup | None) -> list[Any]:
    if markup is None:
        return []
    return [btn for row in markup.inline_keyboard for btn in row]


# ---------------------------------------------------------------------------
# Mock Telegram Bot API Session (real aiogram BaseSession subclass)
# ---------------------------------------------------------------------------


@dataclass
class RecordedCall:
    api_method: str
    method: TelegramMethod[Any]
    payload: dict[str, Any]


FaultHook = Callable[[TelegramMethod[Any], dict[str, Any]], tuple[int, dict[str, Any]] | None]


class MockTelegramSession(BaseSession):
    """In-memory Telegram Bot API session executing real aiogram serialization
    (``prepare_value``) and Pydantic response deserialization (``check_response``).
    """

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[RecordedCall] = []
        self.fault_hooks: list[FaultHook] = []
        self.members: dict[tuple[int, int], dict[str, Any]] = {}
        self.chats: dict[int, dict[str, Any]] = {}
        self.messages: dict[tuple[int, int], Message] = {}
        self.last_message_by_chat: dict[int, Message] = {}
        self._msg_seq = 100
        self._invite_seq = 0

    async def close(self) -> None:
        return None

    async def stream_content(
        self,
        url: str,
        headers: dict[str, Any] | None = None,
        timeout: int = 30,
        chunk_size: int = 65536,
        raise_for_status: bool = True,
    ) -> AsyncGenerator[bytes, None]:
        yield b""

    def clear_calls(self) -> None:
        self.calls.clear()

    def calls_of(self, api_method: str) -> list[RecordedCall]:
        return [c for c in self.calls if c.api_method == api_method]

    def last_call(self, api_method: str) -> RecordedCall:
        matched = self.calls_of(api_method)
        assert matched, f"Expected at least one {api_method} call; recorded: {[c.api_method for c in self.calls]}"
        return matched[-1]

    def set_member(self, chat_id: int, user_id: int, status: str, **extra: Any) -> None:
        user_obj = {"id": int(user_id), "is_bot": False, "first_name": f"User{user_id}"}
        if status == "member":
            data: dict[str, Any] = {"status": "member", "user": user_obj}
        elif status == "left":
            data = {"status": "left", "user": user_obj}
        elif status == "kicked":
            data = {"status": "kicked", "user": user_obj, "until_date": 0}
        elif status == "creator":
            data = {"status": "creator", "user": user_obj, "is_anonymous": False}
        elif status == "administrator":
            data = {
                "status": "administrator",
                "user": user_obj,
                "can_be_edited": False,
                "is_anonymous": False,
                "can_manage_chat": True,
                "can_delete_messages": True,
                "can_manage_video_chats": False,
                "can_restrict_members": True,
                "can_promote_members": False,
                "can_change_info": True,
                "can_invite_users": True,
                "can_post_stories": False,
                "can_edit_stories": False,
                "can_delete_stories": False,
                "can_send_welcome_messages": False,
            }
        elif status == "restricted":
            data = {
                "status": "restricted",
                "user": user_obj,
                "is_member": True,
                "can_send_messages": False,
                "can_send_audios": False,
                "can_send_documents": False,
                "can_send_photos": False,
                "can_send_videos": False,
                "can_send_video_notes": False,
                "can_send_voice_notes": False,
                "can_send_polls": False,
                "can_send_other_messages": False,
                "can_add_web_page_previews": False,
                "can_react_to_messages": False,
                "can_edit_tag": False,
                "can_change_info": False,
                "can_invite_users": False,
                "can_pin_messages": False,
                "can_manage_topics": False,
                "until_date": 0,
            }
        else:
            raise ValueError(f"Unsupported member status: {status}")
        data.update(extra)
        self.members[(int(chat_id), int(user_id))] = data

    def _next_msg_id(self) -> int:
        self._msg_seq += 1
        return self._msg_seq

    @staticmethod
    def _bot_user_dict() -> dict[str, Any]:
        return {
            "id": BOT_ID,
            "is_bot": True,
            "first_name": "StarsAccessBot",
            "username": BOT_USERNAME,
        }

    @staticmethod
    def _chat_dict(chat_id: int) -> dict[str, Any]:
        ctype = "channel" if int(chat_id) < 0 else "private"
        return {"id": int(chat_id), "type": ctype, "title" if ctype == "channel" else "first_name": f"Chat{chat_id}"}

    @staticmethod
    def _inline_markup_dict(reply_markup: Any) -> dict[str, Any] | None:
        if isinstance(reply_markup, InlineKeyboardMarkup):
            return reply_markup.model_dump(exclude_none=True, warnings=False)
        return None

    def _serialize_method(self, bot: Bot, method: TelegramMethod[Any]) -> dict[str, Any]:
        files: dict[str, Any] = {}
        payload: dict[str, Any] = {}
        for key, value in method.model_dump(warnings=False).items():
            prepared = self.prepare_value(value, bot=bot, files=files)
            if prepared is not None:
                payload[key] = prepared
        return payload

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[TelegramType],
        timeout: int | None = None,
    ) -> TelegramType:
        # Yield briefly so concurrent tasks (e.g. double-tap race tests) interleave naturally like real I/O.
        await asyncio.sleep(0)
        payload = self._serialize_method(bot, method)
        self.calls.append(RecordedCall(method.__api_method__, method, payload))

        for hook in list(self.fault_hooks):
            injected = hook(method, payload)
            if injected is not None:
                status_code, err_body = injected
                self.check_response(bot=bot, method=method, status_code=status_code, content=json.dumps(err_body))

        result = self._build_result(method)
        response = self.check_response(
            bot=bot,
            method=method,
            status_code=200,
            content=json.dumps({"ok": True, "result": result}),
        )
        out = response.result
        if isinstance(out, Message):
            self.messages[(out.chat.id, out.message_id)] = out
            self.last_message_by_chat[out.chat.id] = out
        return out

    def _build_result(self, method: TelegramMethod[Any]) -> Any:
        now = int(time.time())

        if isinstance(method, GetMe):
            return {
                **self._bot_user_dict(),
                "can_join_groups": True,
                "can_read_all_group_messages": False,
                "supports_guest_queries": False,
                "supports_inline_queries": False,
                "needs_inline_query_location": False,
                "can_connect_to_business": False,
                "has_main_web_app": False,
                "has_topics_enabled": False,
                "allows_users_to_create_topics": False,
                "has_topic_sidebar": False,
                "can_manage_bots": False,
                "supports_join_request_queries": False,
            }

        if isinstance(method, GetChat):
            cid = int(method.chat_id)
            return self.chats.get(
                cid,
                {
                    "id": cid,
                    "type": "channel",
                    "title": f"Channel {cid}",
                    "accent_color_id": 0,
                    "max_reaction_count": 11,
                    "accepted_gift_types": {
                        "unlimited_gifts": False,
                        "limited_gifts": False,
                        "unique_gifts": False,
                        "premium_subscription": False,
                    },
                },
            )

        if isinstance(method, GetChatMember):
            key = (int(method.chat_id), int(method.user_id))
            return self.members.get(
                key,
                {
                    "status": "left",
                    "user": {"id": int(method.user_id), "is_bot": False, "first_name": f"User{method.user_id}"},
                },
            )

        if isinstance(method, SendMessage):
            msg: dict[str, Any] = {
                "message_id": self._next_msg_id(),
                "date": now,
                "chat": self._chat_dict(int(method.chat_id)),
                "from": self._bot_user_dict(),
                "text": method.text,
            }
            if rm := self._inline_markup_dict(method.reply_markup):
                msg["reply_markup"] = rm
            return msg

        if isinstance(method, SendPhoto):
            msg = {
                "message_id": self._next_msg_id(),
                "date": now,
                "chat": self._chat_dict(int(method.chat_id)),
                "from": self._bot_user_dict(),
                "photo": [
                    {
                        "file_id": str(method.photo),
                        "file_unique_id": f"u_{method.photo}",
                        "width": 800,
                        "height": 600,
                    }
                ],
                "caption": method.caption,
            }
            if rm := self._inline_markup_dict(method.reply_markup):
                msg["reply_markup"] = rm
            return msg

        if isinstance(method, SendVideo):
            msg = {
                "message_id": self._next_msg_id(),
                "date": now,
                "chat": self._chat_dict(int(method.chat_id)),
                "from": self._bot_user_dict(),
                "video": {
                    "file_id": str(method.video),
                    "file_unique_id": f"u_{method.video}",
                    "width": 1280,
                    "height": 720,
                    "duration": 10,
                },
                "caption": method.caption,
            }
            if rm := self._inline_markup_dict(method.reply_markup):
                msg["reply_markup"] = rm
            return msg

        if isinstance(method, SendAnimation):
            msg = {
                "message_id": self._next_msg_id(),
                "date": now,
                "chat": self._chat_dict(int(method.chat_id)),
                "from": self._bot_user_dict(),
                "animation": {
                    "file_id": str(method.animation),
                    "file_unique_id": f"u_{method.animation}",
                    "width": 320,
                    "height": 240,
                    "duration": 3,
                },
                "caption": method.caption,
            }
            if rm := self._inline_markup_dict(method.reply_markup):
                msg["reply_markup"] = rm
            return msg

        if isinstance(method, EditMessageText):
            cid = int(method.chat_id or 0)
            mid = int(method.message_id or self._next_msg_id())
            msg = {
                "message_id": mid,
                "date": now,
                "chat": self._chat_dict(cid),
                "from": self._bot_user_dict(),
                "text": method.text,
            }
            if rm := self._inline_markup_dict(method.reply_markup):
                msg["reply_markup"] = rm
            return msg

        if isinstance(method, EditMessageMedia):
            cid = int(method.chat_id or 0)
            mid = int(method.message_id or self._next_msg_id())
            media = method.media
            msg = {
                "message_id": mid,
                "date": now,
                "chat": self._chat_dict(cid),
                "from": self._bot_user_dict(),
                "caption": getattr(media, "caption", None),
            }
            if isinstance(media, InputMediaPhoto):
                msg["photo"] = [
                    {
                        "file_id": str(media.media),
                        "file_unique_id": f"u_{media.media}",
                        "width": 800,
                        "height": 600,
                    }
                ]
            elif isinstance(media, InputMediaVideo):
                msg["video"] = {
                    "file_id": str(media.media),
                    "file_unique_id": f"u_{media.media}",
                    "width": 1280,
                    "height": 720,
                    "duration": 10,
                }
            elif isinstance(media, InputMediaAnimation):
                msg["animation"] = {
                    "file_id": str(media.media),
                    "file_unique_id": f"u_{media.media}",
                    "width": 320,
                    "height": 240,
                    "duration": 3,
                }
            if rm := self._inline_markup_dict(method.reply_markup):
                msg["reply_markup"] = rm
            return msg

        if isinstance(method, SendInvoice):
            total = sum(int(p.amount) for p in method.prices)
            return {
                "message_id": self._next_msg_id(),
                "date": now,
                "chat": self._chat_dict(int(method.chat_id)),
                "from": self._bot_user_dict(),
                "invoice": {
                    "title": method.title,
                    "description": method.description,
                    "start_parameter": method.start_parameter or "",
                    "currency": method.currency,
                    "total_amount": total,
                },
            }

        if isinstance(method, CreateChatInviteLink):
            self._invite_seq += 1
            expire_ts = (
                int(method.expire_date.timestamp())
                if hasattr(method.expire_date, "timestamp")
                else (int(method.expire_date) if method.expire_date else None)
            )
            return {
                "invite_link": f"https://t.me/+inv{self._invite_seq}",
                "creator": self._bot_user_dict(),
                "creates_join_request": bool(method.creates_join_request),
                "is_primary": False,
                "is_revoked": False,
                "name": method.name,
                "expire_date": expire_ts,
            }

        if isinstance(method, BanChatMember):
            self.set_member(int(method.chat_id), int(method.user_id), "kicked")
            return True

        if isinstance(method, UnbanChatMember):
            self.set_member(int(method.chat_id), int(method.user_id), "left")
            return True

        if isinstance(
            method,
            (
                DeleteMessage,
                AnswerCallbackQuery,
                AnswerPreCheckoutQuery,
                ApproveChatJoinRequest,
                DeclineChatJoinRequest,
            ),
        ):
            return True

        raise NotImplementedError(f"MockTelegramSession does not handle {type(method).__name__}")


# ---------------------------------------------------------------------------
# E2E Harness driving the real aiogram Dispatcher
# ---------------------------------------------------------------------------


class BotHarness:
    def __init__(self, owners: frozenset[int] = DEFAULT_OWNERS) -> None:
        self.store = Store(":memory:")
        self.session = MockTelegramSession()
        self.bot = Bot(
            token="123456:TESTTOKEN_ABCdef1234567890",
            session=self.session,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        self.owners = owners
        self.access = Access(self.bot, self.store, owners)
        self.dp = Dispatcher()
        self.dp.include_router(self.access.router)
        self.dp.include_router(build_payment_router(self.store, self.access, owners))
        self.dp.include_router(build_admin_router(owners, self.store, self.access))
        self.dp.include_router(build_user_router(self.store, self.access, owners))
        self._update_seq = 0
        self._incoming_msg_seq = 10_000
        self._cb_seq = 0

    def _next_update_id(self) -> int:
        self._update_seq += 1
        return self._update_seq

    def _next_incoming_msg_id(self) -> int:
        self._incoming_msg_seq += 1
        return self._incoming_msg_seq

    @staticmethod
    def _make_user(
        user_id: int,
        *,
        username: str | None = None,
        first_name: str = "Tester",
        language_code: str | None = "en",
    ) -> User:
        return User(
            id=user_id,
            is_bot=False,
            first_name=first_name,
            username=username,
            language_code=language_code,
        )

    async def send_text(
        self,
        user_id: int,
        text: str,
        *,
        username: str | None = "tester",
        first_name: str = "Tester",
        language_code: str | None = "en",
    ) -> Any:
        user = self._make_user(user_id, username=username, first_name=first_name, language_code=language_code)
        msg = Message(
            message_id=self._next_incoming_msg_id(),
            date=int(time.time()),
            chat=Chat(id=user_id, type="private", first_name=first_name, username=username),
            from_user=user,
            text=text,
        )
        update = Update(update_id=self._next_update_id(), message=msg)
        return await self.dp.feed_update(self.bot, update)

    async def click(
        self,
        user_id: int,
        callback_data: str,
        *,
        message: Message | None = None,
        username: str | None = "tester",
        first_name: str = "Tester",
        language_code: str | None = "en",
    ) -> Any:
        self._cb_seq += 1
        user = self._make_user(user_id, username=username, first_name=first_name, language_code=language_code)
        target_msg = message or self.session.last_message_by_chat.get(user_id)
        if target_msg is None:
            target_msg = Message(
                message_id=self._next_incoming_msg_id(),
                date=int(time.time()),
                chat=Chat(id=user_id, type="private", first_name=first_name, username=username),
                from_user=User(id=BOT_ID, is_bot=True, first_name="StarsAccessBot", username=BOT_USERNAME),
                text="seed",
            )
        cb = CallbackQuery(
            id=f"cb_{self._cb_seq}",
            from_user=user,
            chat_instance=f"ci_{user_id}",
            message=target_msg,
            data=callback_data,
        )
        update = Update(update_id=self._next_update_id(), callback_query=cb)
        return await self.dp.feed_update(self.bot, update)

    async def send_pre_checkout(
        self,
        user_id: int,
        payload: str,
        total_amount: int,
        *,
        currency: str = "XTR",
        language_code: str | None = "en",
    ) -> Any:
        self._cb_seq += 1
        user = self._make_user(user_id, language_code=language_code)
        pcq = PreCheckoutQuery(
            id=f"pcq_{self._cb_seq}",
            from_user=user,
            currency=currency,
            total_amount=total_amount,
            invoice_payload=payload,
        )
        update = Update(update_id=self._next_update_id(), pre_checkout_query=pcq)
        return await self.dp.feed_update(self.bot, update)

    async def send_successful_payment(
        self,
        user_id: int,
        payload: str,
        total_amount: int,
        charge_id: str,
        *,
        currency: str = "XTR",
        username: str | None = "buyer",
        first_name: str = "Buyer",
        language_code: str | None = "en",
    ) -> Any:
        user = self._make_user(user_id, username=username, first_name=first_name, language_code=language_code)
        payment = SuccessfulPayment(
            currency=currency,
            total_amount=total_amount,
            invoice_payload=payload,
            telegram_payment_charge_id=charge_id,
            provider_payment_charge_id=f"prov_{charge_id}",
        )
        msg = Message(
            message_id=self._next_incoming_msg_id(),
            date=int(time.time()),
            chat=Chat(id=user_id, type="private", first_name=first_name, username=username),
            from_user=user,
            successful_payment=payment,
        )
        update = Update(update_id=self._next_update_id(), message=msg)
        return await self.dp.feed_update(self.bot, update)

    async def send_join_request(
        self,
        chat_id: int,
        user_id: int,
        link_name: str | None,
        *,
        language_code: str | None = "en",
        username: str | None = "joiner",
        first_name: str = "Joiner",
    ) -> Any:
        user = self._make_user(user_id, username=username, first_name=first_name, language_code=language_code)
        invite_link = (
            ChatInviteLink(
                invite_link="https://t.me/+req",
                creator=User(id=BOT_ID, is_bot=True, first_name="StarsAccessBot", username=BOT_USERNAME),
                creates_join_request=True,
                is_primary=False,
                is_revoked=False,
                name=link_name,
            )
            if link_name is not None
            else None
        )
        req = ChatJoinRequest(
            chat=Chat(id=chat_id, type="channel", title=f"Channel {chat_id}"),
            from_user=user,
            user_chat_id=user_id,
            date=int(time.time()),
            invite_link=invite_link,
        )
        update = Update(update_id=self._next_update_id(), chat_join_request=req)
        return await self.dp.feed_update(self.bot, update)

    def seed_basic_catalog(self) -> tuple[int, int, int]:
        """Seed two enabled channels and one enabled VIP bundle. Returns (ch1, ch2, bundle_id)."""
        ch1, ch2 = -100111, -100222
        self.store.add_channel(ch1, "Alpha Signals")
        self.store.update_channel(
            ch1,
            description="Private trading alpha.",
            prices={7: 50, 30: 150},
            enabled=True,
            sort_order=1,
        )
        self.store.add_channel(ch2, "Insider News")
        self.store.update_channel(
            ch2,
            description="Breaking curated news.",
            prices={30: 100},
            enabled=True,
            sort_order=2,
        )
        bundle = self.store.add_bundle("All Access VIP", [ch1, ch2])
        self.store.update_bundle(
            bundle.id,
            description="Both channels together.",
            prices={30: 200, 90: 500},
            enabled=True,
        )
        return ch1, ch2, bundle.id

    async def aclose(self) -> None:
        await self.bot.session.close()
        self.store.close()


# ===========================================================================
# 1. Language Auto-Detection, English Default, All 8 Languages & Persistence
# ===========================================================================


@pytest.mark.parametrize(
    ("tg_lang_code", "expected_lang", "expected_snippet"),
    [
        (None, "en", "Welcome"),
        ("", "en", "Welcome"),
        ("ja", "en", "Welcome"),
        ("tr", "en", "Welcome"),
        ("id", "id", "Selamat datang"),
        ("id-ID", "id", "Selamat datang"),
        ("in", "id", "Selamat datang"),
        ("ar", "ar", "مرحباً"),
        ("ar-SA", "ar", "مرحباً"),
        ("ar-EG", "ar", "مرحباً"),
    ],
)
@_async_test
async def test_language_autodetect_english_default_id_and_ar(
    tg_lang_code: str | None,
    expected_lang: str,
    expected_snippet: str,
) -> None:
    h = BotHarness()
    try:
        uid = 1001
        await h.send_text(uid, "/start", first_name="Sora", language_code=tg_lang_code)
        profile = h.store.user(uid)
        assert profile is not None
        assert profile.lang == expected_lang
        assert profile.lang_manual is False

        sent = h.session.last_message_by_chat[uid]
        assert sent.text is not None
        assert_valid_telegram_html(sent.text)
        assert_valid_markup(sent.reply_markup)
        assert expected_snippet in sent.text
        # Catalog button text must match expected language
        catalog_btn = _all_buttons(sent.reply_markup)[0]
        assert catalog_btn.text == DEFAULT_BUTTONS[expected_lang]["nav_catalog"]
    finally:
        await h.aclose()


@pytest.mark.parametrize("lang", LANGUAGES)
@_async_test
async def test_all_eight_languages_full_navigation_and_valid_html(lang: str) -> None:
    h = BotHarness()
    try:
        ch1, _ch2, bid = h.seed_basic_catalog()
        uid = 2000 + LANGUAGES.index(lang)
        # Seed active sub so subscriptions screen exercises active list rendering too
        h.store.record_user(uid, f"u{uid}", "Alice", language_code=lang)
        h.store.grant_manual_access(uid, ch1, 10)

        # /start -> Home
        await h.send_text(uid, "/start", first_name="Alice", language_code=lang)
        home_msg = h.session.last_message_by_chat[uid]
        assert home_msg.text is not None
        assert_valid_telegram_html(home_msg.text)
        assert_valid_markup(home_msg.reply_markup)
        assert DEFAULT_BUTTONS[lang]["nav_catalog"] in [b.text for b in _all_buttons(home_msg.reply_markup)]

        # Catalog
        await h.click(uid, "ui:catalog", language_code=lang)
        cat_msg = h.session.last_message_by_chat[uid]
        assert cat_msg.text is not None
        assert_valid_telegram_html(cat_msg.text)
        assert_valid_markup(cat_msg.reply_markup)
        assert DEFAULT_SCREENS[lang]["catalog"].splitlines()[0].split("<b>", 1)[1].split("</b>", 1)[0] in cat_msg.text

        # Channel card
        await h.click(uid, f"ui:channel:{ch1}", language_code=lang)
        ch_msg = h.session.last_message_by_chat[uid]
        assert ch_msg.text is not None
        assert_valid_telegram_html(ch_msg.text)
        assert_valid_markup(ch_msg.reply_markup)
        assert "Alpha Signals" in ch_msg.text
        assert DEFAULT_BUTTONS[lang]["apply_promo"] in [b.text for b in _all_buttons(ch_msg.reply_markup)]

        # Bundle card
        await h.click(uid, f"ui:bundle:{bid}", language_code=lang)
        bd_msg = h.session.last_message_by_chat[uid]
        assert bd_msg.text is not None
        assert_valid_telegram_html(bd_msg.text)
        assert_valid_markup(bd_msg.reply_markup)
        assert "All Access VIP" in bd_msg.text
        assert "Alpha Signals" in bd_msg.text

        # Subscriptions
        await h.click(uid, "ui:subs", language_code=lang)
        subs_msg = h.session.last_message_by_chat[uid]
        assert subs_msg.text is not None
        assert_valid_telegram_html(subs_msg.text)
        assert_valid_markup(subs_msg.reply_markup)
        assert DEFAULT_BUTTONS[lang]["renew"] in [b.text for b in _all_buttons(subs_msg.reply_markup)]

        # Promo
        await h.click(uid, "ui:promo", language_code=lang)
        promo_msg = h.session.last_message_by_chat[uid]
        assert promo_msg.text is not None
        assert_valid_telegram_html(promo_msg.text)
        assert_valid_markup(promo_msg.reply_markup)
        assert DEFAULT_SCREENS[lang]["promo"].splitlines()[0].split("<b>", 1)[1].split("</b>", 1)[0] in promo_msg.text

        # Referral
        await h.click(uid, "ui:ref", language_code=lang)
        ref_msg = h.session.last_message_by_chat[uid]
        assert ref_msg.text is not None
        assert_valid_telegram_html(ref_msg.text)
        assert_valid_markup(ref_msg.reply_markup)
        assert f"https://t.me/{BOT_USERNAME}?start=ref_{uid}" in ref_msg.text
        assert DEFAULT_BUTTONS[lang]["copy_ref"] in [b.text for b in _all_buttons(ref_msg.reply_markup)]

        # Help
        await h.click(uid, "ui:help", language_code=lang)
        help_msg = h.session.last_message_by_chat[uid]
        assert help_msg.text is not None
        assert_valid_telegram_html(help_msg.text)
        assert_valid_markup(help_msg.reply_markup)
        assert DEFAULT_SCREENS[lang]["help"].splitlines()[0].split("<b>", 1)[1].split("</b>", 1)[0] in help_msg.text

        # Language menu
        await h.click(uid, "ui:lang", language_code=lang)
        lang_msg = h.session.last_message_by_chat[uid]
        assert lang_msg.text is not None
        assert_valid_telegram_html(lang_msg.text)
        assert_valid_markup(lang_msg.reply_markup)
        assert LANGUAGE_NAMES[lang] in lang_msg.text
    finally:
        await h.aclose()


@_async_test
async def test_manual_language_switch_persists_across_subsequent_start() -> None:
    h = BotHarness()
    try:
        uid = 2100
        await h.send_text(uid, "/start", language_code="ru")
        assert h.store.user(uid).lang == "ru"
        assert h.store.user(uid).lang_manual is False

        for chosen_lang, later_tg_code, expected_heading in (
            ("ar", "ru", "مرحباً"),
            ("id", "de", "Selamat datang"),
            ("en", "fr", "Welcome"),
        ):
            await h.click(uid, f"ui:setlang:{chosen_lang}", language_code="ru")
            profile = h.store.user(uid)
            assert profile is not None
            assert profile.lang == chosen_lang
            assert profile.lang_manual is True
            cb_ans = h.session.last_call("answerCallbackQuery").method
            assert isinstance(cb_ans, AnswerCallbackQuery)
            assert LANGUAGE_NAMES[chosen_lang] in (cb_ans.text or "")

            # Subsequent /start with a completely different Telegram language_code MUST preserve manual choice!
            await h.send_text(uid, "/start", language_code=later_tg_code)
            profile_after = h.store.user(uid)
            assert profile_after is not None
            assert profile_after.lang == chosen_lang
            assert profile_after.lang_manual is True
            assert expected_heading in (h.session.last_message_by_chat[uid].text or "")
    finally:
        await h.aclose()


# ===========================================================================
# 2. All /start Deep Links & Multi-Owner New-User Alerts
# ===========================================================================


@_async_test
async def test_start_deep_links_plain_utm_promo_channel_and_bundle() -> None:
    h = BotHarness()
    try:
        ch1, _ch2, bid = h.seed_basic_catalog()
        h.store.create_promo("SPRING15", "percent", 15, max_uses=10)

        # Plain /start
        await h.send_text(3001, "/start", first_name="Plain", language_code="en")
        u_plain = h.store.user(3001)
        assert u_plain is not None and u_plain.utm_source is None and u_plain.referrer_id is None
        assert "Welcome" in (h.session.last_message_by_chat[3001].text or "")

        # UTM campaign /start yt_campaign
        await h.send_text(3002, "/start yt_campaign", first_name="Yt", language_code="en")
        u_utm = h.store.user(3002)
        assert u_utm is not None and u_utm.utm_source == "yt_campaign"

        # Promo deep link /start promo_SPRING15
        await h.send_text(3003, "/start promo_spring15", first_name="Prom", language_code="en")
        u_promo = h.store.user(3003)
        assert u_promo is not None
        assert u_promo.active_promo == "SPRING15"
        assert u_promo.utm_source == "promo_spring15"
        assert "SPRING15" in (h.session.last_message_by_chat[3003].text or "")

        # Channel deep link /start ch_<cid>
        await h.send_text(3004, f"/start ch_{ch1}", first_name="Chan", language_code="en")
        msg_ch = h.session.last_message_by_chat[3004]
        assert "Alpha Signals" in (msg_ch.text or "")
        assert any(b.callback_data == f"buy:ch:{ch1}:30" for b in _all_buttons(msg_ch.reply_markup))

        # Bundle deep link /start bd_<bid>
        await h.send_text(3005, f"/start bd_{bid}", first_name="Bund", language_code="en")
        msg_bd = h.session.last_message_by_chat[3005]
        assert "All Access VIP" in (msg_bd.text or "")
        assert any(b.callback_data == f"buy:bd:{bid}:30" for b in _all_buttons(msg_bd.reply_markup))

        # Nonexistent / disabled channel or bundle falls back to Home
        await h.send_text(3006, "/start ch_-999999", first_name="Fallback", language_code="en")
        assert "Welcome" in (h.session.last_message_by_chat[3006].text or "")
        await h.send_text(3007, "/start bd_999999", first_name="FallbackB", language_code="en")
        assert "Welcome" in (h.session.last_message_by_chat[3007].text or "")
    finally:
        await h.aclose()


@_async_test
async def test_start_referral_deep_links_valid_fake_and_self() -> None:
    h = BotHarness()
    try:
        # Create legitimate existing referrer
        await h.send_text(3100, "/start", username="referrer", first_name="Ref", language_code="en")
        assert h.store.system_promos_count() == 0

        # 1. Valid referral -> creates referral row + REFW* welcome promo + welcome notice + Home
        h.session.clear_calls()
        await h.send_text(3101, "/start ref_3100", username="friend", first_name="Friend", language_code="en")
        u_friend = h.store.user(3101)
        assert u_friend is not None
        assert u_friend.referrer_id == 3100
        assert u_friend.active_promo is not None
        assert u_friend.active_promo.startswith("REFW")
        welcome_promo = h.store.promo(u_friend.active_promo)
        assert welcome_promo is not None
        assert welcome_promo.kind == "percent"
        assert welcome_promo.value == 10
        assert welcome_promo.max_uses == 1
        assert welcome_promo.is_system is True
        assert h.store.referral_for_invitee(3101) is not None
        sent_to_friend = [
            c.method.text
            for c in h.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) == 3101
        ]
        assert len(sent_to_friend) == 2
        assert "10%" in sent_to_friend[0]
        assert "Welcome" in sent_to_friend[1]

        # 2. Fake nonexistent referrer (ref_999999) -> NO referral, NO discount!
        h.session.clear_calls()
        await h.send_text(3102, "/start ref_999999", first_name="Scammer", language_code="en")
        u_fake = h.store.user(3102)
        assert u_fake is not None
        assert u_fake.referrer_id is None
        assert u_fake.active_promo is None
        assert h.store.referral_for_invitee(3102) is None
        assert h.store.system_promos_count() == 1  # only user 3101's REFW* exists
        sent_to_fake = [
            c.method.text
            for c in h.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) == 3102
        ]
        assert len(sent_to_fake) == 1  # only Home, no welcome discount notice

        # 3. Self-referral (ref_<self>) -> blocked! NO referral, NO discount!
        h.session.clear_calls()
        await h.send_text(3103, "/start ref_3103", first_name="SelfRef", language_code="en")
        u_self = h.store.user(3103)
        assert u_self is not None
        assert u_self.referrer_id is None
        assert u_self.active_promo is None
        assert h.store.referral_for_invitee(3103) is None
        assert h.store.system_promos_count() == 1
    finally:
        await h.aclose()


@_async_test
async def test_multi_owner_notify_new_user_and_forbidden_resilience() -> None:
    h = BotHarness(owners=frozenset({9001, 9002}))
    try:
        h.store.set_setting("notify_new_user", "1")

        # Both owners reachable -> both receive alert for brand-new user
        await h.send_text(3201, "/start ad_tiktok", username="alice", first_name="Alice", language_code="id")
        owner_msgs = [
            (int(c.method.chat_id), c.method.text)
            for c in h.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) in {9001, 9002}
        ]
        assert {cid for cid, _ in owner_msgs} == {9001, 9002}
        for _, txt in owner_msgs:
            assert_valid_telegram_html(txt)
            assert "3201" in txt and "@alice" in txt and "ad_tiktok" in txt

        # Returning user /start must NOT trigger another new-user alert
        h.session.clear_calls()
        await h.send_text(3201, "/start", username="alice", first_name="Alice", language_code="id")
        owner_msgs_again = [
            c for c in h.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) in {9001, 9002}
        ]
        assert owner_msgs_again == []

        # Owner 9001 blocks the bot (TelegramForbiddenError) -> Owner 9002 STILL gets the alert!
        def _block_owner_9001(method: TelegramMethod[Any], _payload: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
            if isinstance(method, SendMessage) and int(method.chat_id) == 9001:
                return 403, {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked by the user"}
            return None

        h.session.fault_hooks.append(_block_owner_9001)
        h.session.clear_calls()
        await h.send_text(3202, "/start", username="bob", first_name="Bob", language_code="ar")
        delivered_to_9002 = [
            c.method.text
            for c in h.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) == 9002
        ]
        assert len(delivered_to_9002) == 1
        assert "3202" in delivered_to_9002[0]
        # User 3202 still received their Home screen cleanly
        assert "مرحباً" in (h.session.last_message_by_chat[3202].text or "")
    finally:
        await h.aclose()


# ===========================================================================
# 3. Catalog, Channel Cards, VIP Bundles, Media Transitions, Links & Commands
# ===========================================================================


@_async_test
async def test_catalog_empty_active_order_prices_and_owned_checkmark() -> None:
    h = BotHarness()
    try:
        uid = 4001
        await h.send_text(uid, "/start", language_code="en")

        # Empty catalog -> catalog_empty
        await h.click(uid, "ui:catalog", language_code="en")
        empty_text = h.session.last_message_by_chat[uid].text or ""
        assert "Catalog is empty" in empty_text

        # Seed active items + hidden/unpriced items
        ch1, ch2, bid = h.seed_basic_catalog()
        h.store.add_channel(-100333, "Disabled Hidden")
        h.store.update_channel(-100333, prices={30: 10}, enabled=False)
        h.store.add_channel(-100444, "No Prices Yet")
        h.store.update_channel(-100444, enabled=True)
        hidden_bd = h.store.add_bundle("Hidden VIP", [ch1])
        h.store.update_bundle(hidden_bd.id, prices={30: 50}, enabled=False)

        # Grant active sub on ch1 so owned checkmark appears
        h.store.grant_manual_access(uid, ch1, 15)

        await h.click(uid, "ui:catalog", language_code="en")
        cat_msg = h.session.last_message_by_chat[uid]
        btns = _all_buttons(cat_msg.reply_markup)
        item_btns = [b for b in btns if b.callback_data and (b.callback_data.startswith(("ui:bundle:", "ui:channel:")))]
        # VIP bundle FIRST, then channels in order; hidden/unpriced omitted
        assert [b.callback_data for b in item_btns] == [f"ui:bundle:{bid}", f"ui:channel:{ch1}", f"ui:channel:{ch2}"]
        assert item_btns[0].text == "All Access VIP (2) · from 200 ⭐"
        assert item_btns[1].text == "✓ Alpha Signals · from 50 ⭐"
        assert item_btns[2].text == "Insider News · from 100 ⭐"

        # Channel card displays active subscription banner for owned channel
        await h.click(uid, f"ui:channel:{ch1}", language_code="en")
        ch_card = h.session.last_message_by_chat[uid]
        assert "Your subscription is active until" in (ch_card.text or "")
        assert_valid_telegram_html(ch_card.text or "")
    finally:
        await h.aclose()


@_async_test
async def test_media_and_text_screen_transitions_photo_video_animation() -> None:
    h = BotHarness()
    try:
        ch1, _ch2, bid = h.seed_basic_catalog()
        h.store.set_screen_media("catalog", "en", "photo", "AgAC_CAT_PHOTO")
        h.store.set_channel_locale(ch1, "en", media_type="video", media_file_id="BAAC_CH1_VIDEO")
        h.store.set_bundle_locale(bid, "en", media_type="animation", media_file_id="CgAC_BD_ANIM")

        uid = 4100
        # 1. /start -> text-only Home (sendMessage)
        await h.send_text(uid, "/start", language_code="en")
        assert h.session.last_message_by_chat[uid].photo is None

        # 2. Text -> Photo (Catalog): must deleteMessage + sendPhoto
        h.session.clear_calls()
        await h.click(uid, "ui:catalog", language_code="en")
        assert len(h.session.calls_of("deleteMessage")) == 1
        assert len(h.session.calls_of("sendPhoto")) == 1
        assert h.session.last_message_by_chat[uid].photo is not None

        # 3. Photo -> Video (Channel card): must editMessageMedia with InputMediaVideo
        h.session.clear_calls()
        await h.click(uid, f"ui:channel:{ch1}", language_code="en")
        assert len(h.session.calls_of("editMessageMedia")) == 1
        edit_vid = h.session.last_call("editMessageMedia").method
        assert isinstance(edit_vid, EditMessageMedia)
        assert isinstance(edit_vid.media, InputMediaVideo)
        assert h.session.last_message_by_chat[uid].video is not None

        # 4. Video -> Animation (Bundle card): must editMessageMedia with InputMediaAnimation
        h.session.clear_calls()
        await h.click(uid, f"ui:bundle:{bid}", language_code="en")
        assert len(h.session.calls_of("editMessageMedia")) == 1
        edit_anim = h.session.last_call("editMessageMedia").method
        assert isinstance(edit_anim, EditMessageMedia)
        assert isinstance(edit_anim.media, InputMediaAnimation)
        assert h.session.last_message_by_chat[uid].animation is not None

        # 5. Animation -> Text (Help): must deleteMessage + sendMessage
        h.session.clear_calls()
        await h.click(uid, "ui:help", language_code="en")
        assert len(h.session.calls_of("deleteMessage")) == 1
        assert len(h.session.calls_of("sendMessage")) == 1
        assert h.session.last_message_by_chat[uid].animation is None
        assert "How It Works" in (h.session.last_message_by_chat[uid].text or "")

        # 6. Text -> Text (Home): must editMessageText in place
        h.session.clear_calls()
        await h.click(uid, "ui:home", language_code="en")
        assert len(h.session.calls_of("editMessageText")) == 1
        assert len(h.session.calls_of("deleteMessage")) == 0
    finally:
        await h.aclose()


@_async_test
async def test_custom_url_links_legacy_reply_buttons_and_slash_commands() -> None:
    h = BotHarness()
    try:
        h.seed_basic_catalog()
        h.store.add_screen_link("home", "en", "Support Chat", "https://t.me/support_demo", style="primary")
        h.store.add_screen_link("help", "en", "FAQ Portal", "https://example.com/faq")

        uid = 4200
        # Custom URL link on home (and verify default_lang='en' link fallback for 'es' user)
        await h.send_text(uid, "/start", language_code="es")
        home_btns = _all_buttons(h.session.last_message_by_chat[uid].reply_markup)
        assert any(b.text == "Support Chat" and b.url == "https://t.me/support_demo" for b in home_btns)

        # Slash commands: /catalog, /subs, /lang, /help
        await h.send_text(uid, "/catalog", language_code="en")
        assert "All Access VIP" in " ".join(b.text for b in _all_buttons(h.session.last_message_by_chat[uid].reply_markup))

        await h.send_text(uid, "/subs", language_code="en")
        assert h.session.last_message_by_chat[uid].text is not None

        await h.send_text(uid, "/lang", language_code="en")
        assert any(b.callback_data == "ui:setlang:ar" for b in _all_buttons(h.session.last_message_by_chat[uid].reply_markup))

        await h.send_text(uid, "/help", language_code="en")
        help_btns = _all_buttons(h.session.last_message_by_chat[uid].reply_markup)
        assert any(b.text == "FAQ Portal" and b.url == "https://example.com/faq" for b in help_btns)

        # /cancel clears active FSM state (PROMO_CODE); user lang auto-updated to 'en' on /catalog above
        h.store.create_promo("CANCELME", "percent", 20)
        await h.click(uid, "ui:promo", language_code="en")
        await h.send_text(uid, "/cancel", language_code="en")
        assert tr("en", "cancelled") in (h.session.last_message_by_chat[uid].text or "")
        # After /cancel, sending a promo code text should NOT activate it
        h.session.clear_calls()
        await h.send_text(uid, "CANCELME", language_code="en")
        assert h.store.user(uid).active_promo is None
        assert h.session.calls_of("sendMessage") == []

        # Legacy reply-button text commands
        for legacy_text in (CATALOG, MY_SUBSCRIPTIONS, HELP):
            h.session.clear_calls()
            await h.send_text(uid, legacy_text, language_code="en")
            # Removes legacy reply keyboard via temp message + delete, then sends screen
            assert len(h.session.calls_of("deleteMessage")) == 1
            assert len(h.session.calls_of("sendMessage")) >= 2
    finally:
        await h.aclose()


# ===========================================================================
# 4. Promo Codes (Percent, Stars, Localized Errors, 100% Free & Trials + Races)
# ===========================================================================


@_async_test
async def test_promo_percent_and_stars_fsm_card_bounce_and_clear() -> None:
    h = BotHarness()
    try:
        ch1, _ch2, bid = h.seed_basic_catalog()
        h.store.create_promo("SAVE20", "percent", 20, max_uses=5)
        h.store.create_promo("MINUS40", "stars", 40, max_uses=5)

        uid = 5001
        await h.send_text(uid, "/start", language_code="en")

        # 1. Apply percent promo via main Promo menu FSM
        await h.click(uid, "ui:promo", language_code="en")
        await h.send_text(uid, "save20", language_code="en")
        assert h.store.user(uid).active_promo == "SAVE20"
        assert "SAVE20" in (h.session.last_message_by_chat[uid].text or "")

        # Verify discounted price shown on channel card (150 - 20% = 120)
        await h.click(uid, f"ui:channel:{ch1}", language_code="en")
        card_btns = _all_buttons(h.session.last_message_by_chat[uid].reply_markup)
        assert any("120 ⭐ (was 150)" in b.text for b in card_btns)
        assert any(b.callback_data == f"ui:promo:clear:ch:{ch1}" for b in card_btns)

        # Clear promo directly from channel card -> bounces back with full price 150
        await h.click(uid, f"ui:promo:clear:ch:{ch1}", language_code="en")
        assert h.store.user(uid).active_promo is None
        card_btns_cleared = _all_buttons(h.session.last_message_by_chat[uid].reply_markup)
        assert any("150 ⭐" in b.text and "was" not in b.text for b in card_btns_cleared)

        # 2. Apply stars promo via channel card (ui:promo:ch:<cid>): test retry on invalid code, then valid bounce!
        await h.click(uid, f"ui:promo:ch:{ch1}", language_code="en")
        await h.send_text(uid, "BADCODE", language_code="en")
        assert "not found" in (h.session.last_message_by_chat[uid].text or "").lower()
        assert h.store.user(uid).active_promo is None  # FSM remains active for retry

        await h.send_text(uid, "MINUS40", language_code="en")
        assert h.store.user(uid).active_promo == "MINUS40"
        # Last message must be the channel card itself with discounted price (150 - 40 = 110)!
        bounced_msg = h.session.last_message_by_chat[uid]
        assert "Alpha Signals" in (bounced_msg.text or "")
        assert any("110 ⭐ (was 150)" in b.text for b in _all_buttons(bounced_msg.reply_markup))

        # 3. Clear from promo screen & apply from bundle card (ui:promo:bd:<bid>)
        await h.click(uid, "ui:promo:clear:promo:0", language_code="en")
        assert h.store.user(uid).active_promo is None

        await h.click(uid, f"ui:promo:bd:{bid}", language_code="en")
        await h.send_text(uid, "MINUS40", language_code="en")
        bounced_bd = h.session.last_message_by_chat[uid]
        assert "All Access VIP" in (bounced_bd.text or "")
        assert any("160 ⭐ (was 200)" in b.text for b in _all_buttons(bounced_bd.reply_markup))

        await h.click(uid, f"ui:promo:clear:bd:{bid}", language_code="en")
        assert h.store.user(uid).active_promo is None
        assert any("200 ⭐" in b.text and "was" not in b.text for b in _all_buttons(h.session.last_message_by_chat[uid].reply_markup))
    finally:
        await h.aclose()


@pytest.mark.parametrize("lang", ["en", "id", "ar"])
@_async_test
async def test_promo_error_states_localized_in_en_id_ar(lang: str) -> None:
    h = BotHarness()
    try:
        ch1, ch2, bid = h.seed_basic_catalog()
        now = int(time.time())
        h.store.create_promo("EXPIRED1", "percent", 10, expires_at=now - 60)
        h.store.create_promo("MAXED1", "percent", 10, max_uses=1)
        h.store.redeem_promo("MAXED1", 99999)
        h.store.create_promo("USED1", "percent", 10, max_uses=5)
        h.store.create_promo("ONLYCH2", "percent", 25, target_type="channel", target_id=ch2)

        uid = 5100 + ["en", "id", "ar"].index(lang)
        await h.send_text(uid, "/start", language_code=lang)
        h.store.redeem_promo("USED1", uid)

        # Enter promo FSM once — invalid attempts keep FSM open so we can check each error cleanly
        await h.click(uid, "ui:promo", language_code=lang)

        for code, expected_key in (
            ("NONEXISTENT", "promo_invalid"),
            ("EXPIRED1", "promo_expired"),
            ("MAXED1", "promo_exhausted"),
            ("USED1", "promo_already_used"),
        ):
            await h.send_text(uid, code, language_code=lang)
            reply = h.session.last_message_by_chat[uid].text or ""
            assert_valid_telegram_html(reply)
            assert tr(lang, expected_key) in reply

        # Wrong-target promo: valid globally, shows localized promo_wrong_target on ch1 and bundle cards!
        await h.send_text(uid, "ONLYCH2", language_code=lang)
        assert h.store.user(uid).active_promo == "ONLYCH2"

        await h.click(uid, f"ui:channel:{ch1}", language_code=lang)
        ch1_text = h.session.last_message_by_chat[uid].text or ""
        assert_valid_telegram_html(ch1_text)
        assert tr(lang, "promo_wrong_target") in ch1_text

        await h.click(uid, f"ui:bundle:{bid}", language_code=lang)
        bd_text = h.session.last_message_by_chat[uid].text or ""
        assert_valid_telegram_html(bd_text)
        assert tr(lang, "promo_wrong_target") in bd_text
    finally:
        await h.aclose()


@_async_test
async def test_promo_100_percent_free_checkout_and_double_tap_atomic(monkeypatch: pytest.MonkeyPatch) -> None:
    h = BotHarness()
    try:
        ch1, _ch2, bid = h.seed_basic_catalog()
        h.store.create_promo("FREE100", "percent", 100, max_uses=1)
        h.store.create_promo("STARSFREE", "stars", 250, max_uses=1)

        uid = 5201
        await h.send_text(uid, "/start", username="freebuyer", first_name="Free", language_code="en")
        await h.click(uid, "ui:promo", language_code="en")
        await h.send_text(uid, "FREE100", language_code="en")

        # First tap on buy:ch:<cid>:30 -> free checkout activates sub + invite link immediately!
        h.session.clear_calls()
        await h.click(uid, f"buy:ch:{ch1}:30", username="freebuyer", first_name="Free", language_code="en")

        assert h.session.calls_of("sendInvoice") == []
        cb_ans = h.session.last_call("answerCallbackQuery").method
        assert isinstance(cb_ans, AnswerCallbackQuery)
        assert cb_ans.text == tr("en", "free_activated")
        assert len(h.session.calls_of("createChatInviteLink")) == 1

        sub_first = h.store.subscription(uid, ch1)
        assert sub_first is not None
        assert h.store.promo("FREE100").used_count == 1
        assert h.store.user(uid).active_promo is None
        assert len(h.store.user_payments(uid)) == 1
        assert h.store.user_payments(uid)[0].stars == 0
        # Both owners notified
        owner_alerts = [
            int(c.method.chat_id)
            for c in h.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) in DEFAULT_OWNERS
        ]
        assert set(owner_alerts) == DEFAULT_OWNERS

        # Second click on the same button MUST NOT double-activate free access
        h.session.clear_calls()
        await h.click(uid, f"buy:ch:{ch1}:30", username="freebuyer", first_name="Free", language_code="en")
        sub_after_second = h.store.subscription(uid, ch1)
        assert sub_after_second is not None
        assert sub_after_second.expires_at == sub_first.expires_at
        assert len(h.store.user_payments(uid)) == 1
        assert h.store.promo("FREE100").used_count == 1

        # Atomic race rejection inside try_redeem_promo: simulate another consumer winning the race
        # between validate_promo() and try_redeem_promo() on STARSFREE for a bundle!
        uid2 = 5202
        await h.send_text(uid2, "/start", language_code="en")
        h.store.set_user_promo(uid2, "STARSFREE")

        real_try_redeem = h.store.try_redeem_promo
        raced = {"done": False}

        def _raced_try_redeem(code: str, user_id: int, **kwargs: Any) -> Any:
            if not raced["done"] and code == "STARSFREE":
                raced["done"] = True
                # Another user consumes the 1-use promo right before uid2's atomic tx!
                real_try_redeem("STARSFREE", 88888, **kwargs)
            return real_try_redeem(code, user_id, **kwargs)

        monkeypatch.setattr(h.store, "try_redeem_promo", _raced_try_redeem)
        h.session.clear_calls()
        await h.click(uid2, f"buy:bd:{bid}:30", language_code="en")

        cb_race = h.session.last_call("answerCallbackQuery").method
        assert isinstance(cb_race, AnswerCallbackQuery)
        assert cb_race.show_alert is True
        assert cb_race.text == strip_tg_emoji_tags(tr("en", "promo_exhausted"))
        assert "<tg-emoji" not in (cb_race.text or "")
        assert h.store.subscriptions(uid2) == []
        assert h.session.calls_of("sendInvoice") == []
        assert h.session.calls_of("createChatInviteLink") == []
    finally:
        await h.aclose()


@_async_test
async def test_promo_trial_single_multi_bundle_and_concurrent_double_tap() -> None:
    # Part A: Single-channel catalog -> trial auto-activates immediately!
    h1 = BotHarness()
    try:
        ch_only = -100701
        h1.store.add_channel(ch_only, "Solo VIP")
        h1.store.update_channel(ch_only, prices={30: 100}, enabled=True)
        h1.store.create_promo("TRY3", "trial", 3, max_uses=5)

        await h1.send_text(5301, "/start", language_code="en")
        await h1.click(5301, "ui:promo", language_code="en")
        await h1.send_text(5301, "TRY3", language_code="en")

        sub = h1.store.subscription(5301, ch_only)
        assert sub is not None and sub.source == "trial"
        assert h1.store.promo("TRY3").used_count == 1
        assert len(h1.session.calls_of("createChatInviteLink")) == 1
        assert "Solo VIP" in (h1.session.last_message_by_chat[5301].text or "")
    finally:
        await h1.aclose()

    # Part B: Multi-channel catalog -> picker + concurrent double-tap atomic rejection + bundle trial!
    h2 = BotHarness()
    try:
        ch1, ch2, bid = h2.seed_basic_catalog()
        h2.store.create_promo("TRIAL5", "trial", 5, max_uses=5)
        h2.store.create_promo("BDTRIAL4", "trial", 4, max_uses=5, target_type="bundle", target_id=bid)

        uid = 5302
        await h2.send_text(uid, "/start", language_code="en")
        await h2.click(uid, "ui:promo", language_code="en")
        await h2.send_text(uid, "TRIAL5", language_code="en")

        # Must show channel picker with ui:trial:TRIAL5:<cid> buttons
        picker = h2.session.last_message_by_chat[uid]
        picker_cbs = [b.callback_data for b in _all_buttons(picker.reply_markup)]
        assert f"ui:trial:TRIAL5:{ch1}" in picker_cbs
        assert f"ui:trial:TRIAL5:{ch2}" in picker_cbs
        assert h2.store.subscriptions(uid) == []

        # Concurrent double-tap on ui:trial:TRIAL5:<ch1>: force BOTH callbacks to reach query.answer()
        # simultaneously (after passing validate_promo) so try_redeem_promo atomically rejects the 2nd!
        h2.session.clear_calls()
        before_ts = int(time.time())
        both_passed_validate = asyncio.Event()
        seen_cb_answers = 0
        orig_make_request = h2.session.make_request

        async def _barrier_make_request(bot: Bot, method: TelegramMethod[Any], timeout: int | None = None) -> Any:
            nonlocal seen_cb_answers
            if isinstance(method, AnswerCallbackQuery):
                seen_cb_answers += 1
                if seen_cb_answers == 2:
                    both_passed_validate.set()
                await both_passed_validate.wait()
            return await orig_make_request(bot, method, timeout=timeout)

        h2.session.make_request = _barrier_make_request  # type: ignore[method-assign]
        try:
            await asyncio.gather(
                h2.click(uid, f"ui:trial:TRIAL5:{ch1}", message=picker, language_code="en"),
                h2.click(uid, f"ui:trial:TRIAL5:{ch1}", message=picker, language_code="en"),
            )
        finally:
            h2.session.make_request = orig_make_request  # type: ignore[method-assign]

        sub_trial = h2.store.subscription(uid, ch1)
        assert sub_trial is not None and sub_trial.source == "trial"
        # Duration must be ~5 days (NOT 10 days!)
        assert sub_trial.expires_at < before_ts + 6 * 86400
        assert h2.store.promo("TRIAL5").used_count == 1
        assert len(h2.session.calls_of("createChatInviteLink")) == 1
        sent_texts = [
            c.method.text
            for c in h2.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) == uid
        ]
        assert any(tr("en", "promo_already_used") in t for t in sent_texts)

        # Sequential third tap -> rejected directly in callback alert
        h2.session.clear_calls()
        await h2.click(uid, f"ui:trial:TRIAL5:{ch2}", message=picker, language_code="en")
        cb_dup = h2.session.last_call("answerCallbackQuery").method
        assert isinstance(cb_dup, AnswerCallbackQuery)
        assert cb_dup.show_alert is True
        assert cb_dup.text == strip_tg_emoji_tags(tr("en", "promo_already_used"))
        assert "<tg-emoji" not in (cb_dup.text or "")
        assert h2.store.subscription(uid, ch2) is None

        # Bundle-targeted trial -> activates ALL channels in bundle!
        uid_bd = 5303
        await h2.send_text(uid_bd, "/start", language_code="en")
        await h2.click(uid_bd, "ui:promo", language_code="en")
        await h2.send_text(uid_bd, "BDTRIAL4", language_code="en")
        assert h2.store.subscription(uid_bd, ch1) is not None
        assert h2.store.subscription(uid_bd, ch2) is not None
        assert h2.store.subscription(uid_bd, ch1).source == "trial"
        assert h2.store.subscription(uid_bd, ch2).source == "trial"
        assert h2.store.promo("BDTRIAL4").used_count == 1
        assert "All Access VIP" in (h2.session.last_message_by_chat[uid_bd].text or "")
    finally:
        await h2.aclose()


# ===========================================================================
# 5. Full Telegram Stars Checkout, Pre-Checkout, Referrals & Idempotency
# ===========================================================================


@_async_test
async def test_full_stars_checkout_channel_and_pre_checkout_validation() -> None:
    h = BotHarness(owners=frozenset({9001, 9002}))
    try:
        cid = -100801
        long_title = "Ultra Exclusive Private Crypto Signals VIP Channel Number One"
        h.store.add_channel(cid, long_title)
        h.store.update_channel(cid, description="Long title test", prices={30: 150}, enabled=True)
        h.store.create_promo("VIP20", "percent", 20, max_uses=5)

        uid = 6001
        await h.send_text(uid, "/start yt_launch", username="buyer1", first_name="Alex", language_code="en")
        await h.click(uid, "ui:promo", language_code="en")
        await h.send_text(uid, "VIP20", language_code="en")

        # 1. buy:ch -> sendInvoice (XTR, 120 stars, title <= 32 chars!)
        h.session.clear_calls()
        await h.click(uid, f"buy:ch:{cid}:30", username="buyer1", first_name="Alex", language_code="en")
        inv = h.session.last_call("sendInvoice").method
        assert isinstance(inv, SendInvoice)
        assert inv.currency == "XTR"
        assert inv.provider_token == ""
        assert len(inv.title) <= 32
        assert len(inv.prices) == 1 and inv.prices[0].amount == 120
        payload = inv.payload

        # 2. pre_checkout_query negative cases
        # 2a. Tampered amount
        await h.send_pre_checkout(uid, payload, total_amount=1, language_code="en")
        ans_tamper = h.session.last_call("answerPreCheckoutQuery").method
        assert isinstance(ans_tamper, AnswerPreCheckoutQuery) and ans_tamper.ok is False

        # 2b. Wrong currency
        await h.send_pre_checkout(uid, payload, total_amount=120, currency="USD", language_code="en")
        assert h.session.last_call("answerPreCheckoutQuery").method.ok is False

        # 2c. Wrong user
        await h.send_pre_checkout(9999, payload, total_amount=120, language_code="en")
        assert h.session.last_call("answerPreCheckoutQuery").method.ok is False

        # 2d. Unknown payload
        await h.send_pre_checkout(uid, "st:c:fake", total_amount=120, language_code="en")
        assert h.session.last_call("answerPreCheckoutQuery").method.ok is False

        # 2e. Disabled channel
        h.store.update_channel(cid, enabled=False)
        await h.send_pre_checkout(uid, payload, total_amount=120, language_code="en")
        assert h.session.last_call("answerPreCheckoutQuery").method.ok is False
        h.store.update_channel(cid, enabled=True)

        # 2f. Disabled promo
        h.store.toggle_promo("VIP20")
        await h.send_pre_checkout(uid, payload, total_amount=120, language_code="en")
        assert h.session.last_call("answerPreCheckoutQuery").method.ok is False
        h.store.toggle_promo("VIP20")

        # 3. Valid pre_checkout_query -> ok=True
        await h.send_pre_checkout(uid, payload, total_amount=120, language_code="en")
        ans_ok = h.session.last_call("answerPreCheckoutQuery").method
        assert isinstance(ans_ok, AnswerPreCheckoutQuery) and ans_ok.ok is True and ans_ok.error_message is None

        # 4. successful_payment -> activates sub, creates join-request link, logs paid, redeems promo, notifies owners
        h.session.clear_calls()
        await h.send_successful_payment(
            uid, payload, 120, "chg_ch_1", username="buyer1", first_name="Alex", language_code="en"
        )
        sub = h.store.subscription(uid, cid)
        assert sub is not None
        assert h.store.order(payload)["status"] == "paid"
        pay = h.store.payment("chg_ch_1")
        assert pay is not None and pay.stars == 120 and pay.discount_stars == 30 and pay.promo_code == "VIP20"
        assert h.store.promo("VIP20").used_count == 1
        assert h.store.user(uid).active_promo is None

        inv_call = h.session.last_call("createChatInviteLink").method
        assert isinstance(inv_call, CreateChatInviteLink)
        assert inv_call.creates_join_request is True
        assert inv_call.name is not None and inv_call.name.startswith("sa:") and len(inv_call.name) <= 32

        buyer_msg = h.session.last_message_by_chat[uid]
        assert "Payment successful" in (buyer_msg.text or "")
        assert_valid_telegram_html(buyer_msg.text or "")
        assert any(b.url and b.url.startswith("https://t.me/+inv") for b in _all_buttons(buyer_msg.reply_markup))

        # Both owners receive sale alert with promo & UTM
        owner_alerts = {
            int(c.method.chat_id): c.method.text
            for c in h.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) in {9001, 9002}
        }
        assert set(owner_alerts.keys()) == {9001, 9002}
        for txt in owner_alerts.values():
            assert_valid_telegram_html(txt)
            assert "Новая покупка" in txt
            assert "VIP20" in txt
            assert "yt_launch" in txt

        # 5. Renewal purchase extends existing subscription & marks renewal badge for owners
        prev_exp = sub.expires_at
        h.session.clear_calls()
        await h.click(uid, f"buy:ch:{cid}:30", username="buyer1", first_name="Alex", language_code="en")
        inv2 = h.session.last_call("sendInvoice").method
        assert isinstance(inv2, SendInvoice) and inv2.prices[0].amount == 150
        await h.send_successful_payment(
            uid, inv2.payload, 150, "chg_ch_2", username="buyer1", first_name="Alex", language_code="en"
        )
        sub2 = h.store.subscription(uid, cid)
        assert sub2 is not None and sub2.expires_at == prev_exp + 30 * 86400
        owner_alert_renew = [
            c.method.text
            for c in h.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) == 9001
        ][-1]
        assert "Продление подписки" in owner_alert_renew
    finally:
        await h.aclose()


@_async_test
async def test_full_stars_checkout_vip_bundle() -> None:
    h = BotHarness(owners=frozenset({9001, 9002}))
    try:
        ch1, ch2, bid = h.seed_basic_catalog()
        h.store.create_promo("BD50", "stars", 50, max_uses=5)

        uid = 6101
        await h.send_text(uid, "/start", username="vipuser", first_name="Vip", language_code="en")
        await h.click(uid, "ui:promo", language_code="en")
        await h.send_text(uid, "BD50", language_code="en")

        h.session.clear_calls()
        await h.click(uid, f"buy:bd:{bid}:30", username="vipuser", first_name="Vip", language_code="en")
        inv = h.session.last_call("sendInvoice").method
        assert isinstance(inv, SendInvoice)
        assert inv.currency == "XTR"
        assert inv.prices[0].amount == 150
        assert len(inv.title) <= 32
        payload = inv.payload

        # Disabled bundle rejected in pre_checkout
        h.store.update_bundle(bid, enabled=False)
        await h.send_pre_checkout(uid, payload, 150, language_code="en")
        assert h.session.last_call("answerPreCheckoutQuery").method.ok is False
        h.store.update_bundle(bid, enabled=True)

        # Valid pre_checkout -> ok=True
        await h.send_pre_checkout(uid, payload, 150, language_code="en")
        assert h.session.last_call("answerPreCheckoutQuery").method.ok is True

        # Successful payment activates BOTH channels and sends 2 join buttons + notifies BOTH owners
        h.session.clear_calls()
        await h.send_successful_payment(
            uid, payload, 150, "chg_bd_1", username="vipuser", first_name="Vip", language_code="en"
        )
        assert h.store.subscription(uid, ch1) is not None
        assert h.store.subscription(uid, ch2) is not None
        pay = h.store.payment("chg_bd_1")
        assert pay is not None and pay.bundle_id == bid and pay.stars == 150 and pay.discount_stars == 50
        assert h.store.promo("BD50").used_count == 1
        assert len(h.session.calls_of("createChatInviteLink")) == 2

        join_urls = [b.url for b in _all_buttons(h.session.last_message_by_chat[uid].reply_markup) if b.url]
        assert len(join_urls) == 2

        owner_ids_notified = {
            int(c.method.chat_id)
            for c in h.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) in {9001, 9002}
        }
        assert owner_ids_notified == {9001, 9002}
    finally:
        await h.aclose()


@_async_test
async def test_referral_rewards_both_paths_days_and_personal_promo() -> None:
    h = BotHarness()
    try:
        ch1, _ch2, _bid = h.seed_basic_catalog()

        # --- Path A: Referrer WITH active subscription gets bonus days ---
        ref_with_sub = 6201
        await h.send_text(ref_with_sub, "/start", first_name="RefActive", language_code="id")
        initial_sub = h.store.grant_manual_access(ref_with_sub, ch1, 10)

        invitee_a = 6202
        await h.send_text(invitee_a, f"/start ref_{ref_with_sub}", first_name="InvA", language_code="en")
        # Invitee A has welcome 10% promo REFW*; 150 -> 135 stars
        await h.click(invitee_a, f"buy:ch:{ch1}:30", first_name="InvA", language_code="en")
        inv_a = h.session.last_call("sendInvoice").method
        assert isinstance(inv_a, SendInvoice) and inv_a.prices[0].amount == 135

        h.session.clear_calls()
        await h.send_successful_payment(invitee_a, inv_a.payload, 135, "chg_ref_a1", first_name="InvA", language_code="en")

        extended_sub = h.store.subscription(ref_with_sub, ch1)
        assert extended_sub is not None
        assert extended_sub.expires_at == initial_sub.expires_at + 7 * 86400
        assert h.store.referral_stats(ref_with_sub) == {"invited": 1, "buyers": 1, "earned_days": 7}
        ref_a_msgs = [
            c.method.text
            for c in h.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) == ref_with_sub
        ]
        assert len(ref_a_msgs) == 1
        assert "+7 hari bonus" in ref_a_msgs[0]

        # Invitee A's SECOND purchase must NOT reward referrer again
        h.session.clear_calls()
        await h.click(invitee_a, f"buy:ch:{ch1}:30", first_name="InvA", language_code="en")
        inv_a2 = h.session.last_call("sendInvoice").method
        await h.send_successful_payment(invitee_a, inv_a2.payload, 150, "chg_ref_a2", first_name="InvA", language_code="en")
        assert h.store.subscription(ref_with_sub, ch1).expires_at == extended_sub.expires_at
        assert h.store.referral_stats(ref_with_sub)["earned_days"] == 7

        # --- Path B: Referrer WITHOUT active subscription gets personal REF* trial promo ---
        ref_no_sub = 6203
        await h.send_text(ref_no_sub, "/start", first_name="RefNoSub", language_code="ar")
        assert h.store.subscriptions(ref_no_sub) == []

        invitee_b = 6204
        await h.send_text(invitee_b, f"/start ref_{ref_no_sub}", first_name="InvB", language_code="en")
        await h.click(invitee_b, f"buy:ch:{ch1}:30", first_name="InvB", language_code="en")
        inv_b = h.session.last_call("sendInvoice").method
        assert isinstance(inv_b, SendInvoice) and inv_b.prices[0].amount == 135

        h.session.clear_calls()
        await h.send_successful_payment(invitee_b, inv_b.payload, 135, "chg_ref_b1", first_name="InvB", language_code="en")

        ref_b_msgs = [
            c.method.text
            for c in h.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) == ref_no_sub
        ]
        assert len(ref_b_msgs) == 1
        assert "<code>REF" in ref_b_msgs[0]
        # Extract generated REF* code and verify it is a valid 7-day 1-use system trial promo
        ref_code = ref_b_msgs[0].split("<code>", 1)[1].split("</code>", 1)[0]
        assert ref_code.startswith("REF")
        promo_obj = h.store.promo(ref_code)
        assert promo_obj is not None
        assert promo_obj.kind == "trial"
        assert promo_obj.value == 7
        assert promo_obj.max_uses == 1
        assert promo_obj.is_system is True
        assert h.store.referral_stats(ref_no_sub) == {"invited": 1, "buyers": 1, "earned_days": 7}
    finally:
        await h.aclose()


@_async_test
async def test_successful_payment_idempotency_and_tampered_payment() -> None:
    h = BotHarness(owners=frozenset({9001, 9002}))
    try:
        ch1, _ch2, _bid = h.seed_basic_catalog()
        uid = 6301
        await h.send_text(uid, "/start", language_code="en")
        await h.click(uid, f"buy:ch:{ch1}:30", language_code="en")
        inv = h.session.last_call("sendInvoice").method
        assert isinstance(inv, SendInvoice)
        payload = inv.payload

        # Tampered amount in successful_payment -> payment_verify_failed, no sub activated!
        h.session.clear_calls()
        await h.send_successful_payment(uid, payload, 1, "chg_tampered", language_code="en")
        assert tr("en", "payment_verify_failed") in (h.session.last_message_by_chat[uid].text or "")
        assert h.store.subscription(uid, ch1) is None
        assert h.store.payment("chg_tampered") is None

        # Valid successful_payment
        h.session.clear_calls()
        await h.send_successful_payment(uid, payload, 150, "chg_idem_1", language_code="en")
        sub1 = h.store.subscription(uid, ch1)
        assert sub1 is not None

        # Exact duplicate successful_payment with same charge_id -> completely idempotent!
        h.session.clear_calls()
        await h.send_successful_payment(uid, payload, 150, "chg_idem_1", language_code="en")
        sub2 = h.store.subscription(uid, ch1)
        assert sub2 is not None and sub2.expires_at == sub1.expires_at
        assert len(h.store.user_payments(uid)) == 1
        assert h.session.calls_of("sendMessage") == []
        assert h.session.calls_of("createChatInviteLink") == []
    finally:
        await h.aclose()


@_async_test
async def test_successful_payment_invite_link_failure_still_completes_accounting() -> None:
    h = BotHarness(owners=frozenset({9001, 9002}))
    try:
        ch1, _ch2, _bid = h.seed_basic_catalog()
        h.store.create_promo("FAILINV10", "percent", 10, max_uses=5)

        referrer_id = 6400
        await h.send_text(referrer_id, "/start", language_code="en")
        ref_sub_before = h.store.grant_manual_access(referrer_id, ch1, 5)

        uid = 6401
        await h.send_text(uid, f"/start ref_{referrer_id}", username="unlucky", first_name="Unlucky", language_code="en")
        # Override welcome promo with our explicit promo
        await h.click(uid, "ui:promo", language_code="en")
        await h.send_text(uid, "FAILINV10", language_code="en")

        await h.click(uid, f"buy:ch:{ch1}:30", language_code="en")
        inv = h.session.last_call("sendInvoice").method
        assert isinstance(inv, SendInvoice) and inv.prices[0].amount == 135

        # Inject TelegramBadRequest on createChatInviteLink!
        def _fail_invite(method: TelegramMethod[Any], _payload: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
            if isinstance(method, CreateChatInviteLink):
                return 400, {"ok": False, "error_code": 400, "description": "Bad Request: not enough rights to manage chat invite link"}
            return None

        h.session.fault_hooks.append(_fail_invite)
        h.session.clear_calls()
        await h.send_successful_payment(
            uid, inv.payload, 135, "chg_fail_inv", username="unlucky", first_name="Unlucky", language_code="en"
        )

        # Despite invite link failure: payment recorded, sub active, promo redeemed, referral rewarded, owners notified!
        assert h.store.subscription(uid, ch1) is not None
        assert h.store.payment("chg_fail_inv") is not None
        assert h.store.promo("FAILINV10").used_count == 1
        assert h.store.subscription(referrer_id, ch1).expires_at == ref_sub_before.expires_at + 7 * 86400
        buyer_msg = h.session.last_message_by_chat[uid].text or ""
        assert_valid_telegram_html(buyer_msg)
        assert "not enough rights" in buyer_msg
        owner_ids_notified = {
            int(c.method.chat_id)
            for c in h.session.calls_of("sendMessage")
            if isinstance(c.method, SendMessage) and int(c.method.chat_id) in {9001, 9002}
        }
        assert owner_ids_notified == {9001, 9002}
    finally:
        await h.aclose()


# ===========================================================================
# 6. Access Control, Join Requests & Background Sweep
# ===========================================================================


@_async_test
async def test_access_callback_active_expired_and_missing_sub() -> None:
    h = BotHarness()
    try:
        ch1, ch2, _bid = h.seed_basic_catalog()
        uid = 7001
        await h.send_text(uid, "/start", language_code="en")
        h.store.grant_manual_access(uid, ch1, 10)

        # Active sub -> creates link, answers link_ready, sends access_link screen
        h.session.clear_calls()
        await h.click(uid, f"access:{ch1}", language_code="en")
        assert len(h.session.calls_of("createChatInviteLink")) == 1
        cb_ok = h.session.last_call("answerCallbackQuery").method
        assert isinstance(cb_ok, AnswerCallbackQuery) and cb_ok.text == tr("en", "link_ready")
        access_msg = h.session.last_message_by_chat[uid]
        assert "Personal Invite" in (access_msg.text or "")
        assert any(b.url and b.url.startswith("https://t.me/+inv") for b in _all_buttons(access_msg.reply_markup))

        # Missing sub on ch2 -> rejects with sub_not_active alert
        h.session.clear_calls()
        await h.click(uid, f"access:{ch2}", language_code="en")
        cb_miss = h.session.last_call("answerCallbackQuery").method
        assert isinstance(cb_miss, AnswerCallbackQuery)
        assert cb_miss.show_alert is True and cb_miss.text == tr("en", "sub_not_active")
        assert h.session.calls_of("createChatInviteLink") == []

        # Expired sub on ch1 -> rejects with sub_not_active alert
        past = int(time.time()) - 3600
        with h.store._tx() as conn:
            conn.execute("UPDATE subscriptions SET expires_at = ? WHERE user_id = ? AND chat_id = ?", (past, uid, ch1))
        h.session.clear_calls()
        await h.click(uid, f"access:{ch1}", language_code="en")
        cb_exp = h.session.last_call("answerCallbackQuery").method
        assert isinstance(cb_exp, AnswerCallbackQuery)
        assert cb_exp.show_alert is True and cb_exp.text == tr("en", "sub_not_active")
        assert h.session.calls_of("createChatInviteLink") == []

        # Missing channel -> rejects with channel_not_found alert
        h.session.clear_calls()
        await h.click(uid, "access:-999777", language_code="en")
        cb_noch = h.session.last_call("answerCallbackQuery").method
        assert isinstance(cb_noch, AnswerCallbackQuery)
        assert cb_noch.show_alert is True and cb_noch.text == tr("en", "channel_not_found")
    finally:
        await h.aclose()


@_async_test
async def test_chat_join_request_approve_decline_localized_and_ignore_unrelated() -> None:
    h = BotHarness()
    try:
        ch1, _ch2, _bid = h.seed_basic_catalog()

        # 1. Active paid user -> approved + 'joined' event logged
        uid_paid = 7101
        await h.send_text(uid_paid, "/start", language_code="en")
        h.store.grant_manual_access(uid_paid, ch1, 10)
        await h.access.invite(uid_paid, ch1)
        paid_link_name = h.session.last_call("createChatInviteLink").method.name

        h.session.clear_calls()
        await h.send_join_request(ch1, uid_paid, paid_link_name, language_code="en")
        assert len(h.session.calls_of("approveChatJoinRequest")) == 1
        assert h.session.calls_of("declineChatJoinRequest") == []

        # 2. Expired user in Arabic -> declined + Arabic join_declined notice!
        uid_ar = 7102
        await h.send_text(uid_ar, "/start", language_code="ar")
        h.store.grant_manual_access(uid_ar, ch1, 1)
        with h.store._tx() as conn:
            conn.execute(
                "UPDATE subscriptions SET expires_at = ? WHERE user_id = ? AND chat_id = ?",
                (int(time.time()) - 10, uid_ar, ch1),
            )
        h.session.clear_calls()
        await h.send_join_request(ch1, uid_ar, f"sa:{abs(ch1)}:{uid_ar}:ab12", language_code="ar")
        assert len(h.session.calls_of("declineChatJoinRequest")) == 1
        ar_notice = h.session.last_message_by_chat[uid_ar].text or ""
        assert_valid_telegram_html(ar_notice)
        assert "الوصول غير نشط" in ar_notice

        # 3. Unpaid user in Indonesian -> declined + Indonesian join_declined notice!
        uid_id = 7103
        await h.send_text(uid_id, "/start", language_code="id")
        h.session.clear_calls()
        await h.send_join_request(ch1, uid_id, f"sa:{abs(ch1)}:{uid_id}:cd34", language_code="id")
        assert len(h.session.calls_of("declineChatJoinRequest")) == 1
        id_notice = h.session.last_message_by_chat[uid_id].text or ""
        assert_valid_telegram_html(id_notice)
        assert "Akses Tidak Aktif" in id_notice

        # 4. Unrelated link names & mismatched user link -> completely ignored!
        h.session.clear_calls()
        await h.send_join_request(ch1, uid_id, "owner_manual_invite", language_code="id")
        await h.send_join_request(ch1, uid_id, None, language_code="id")
        await h.send_join_request(ch1, uid_id, f"sa:{abs(ch1)}:{uid_paid}:ef56", language_code="id")
        assert h.session.calls_of("approveChatJoinRequest") == []
        assert h.session.calls_of("declineChatJoinRequest") == []
    finally:
        await h.aclose()


@_async_test
async def test_access_sweep_reminders_expired_kicks_and_multi_owner_protection() -> None:
    owners = frozenset({9001, 9002})
    h = BotHarness(owners=owners)
    try:
        ch1, _ch2, _bid = h.seed_basic_catalog()
        now = int(time.time())

        # Seed users:
        # 7201 (en): expires in 12h -> should receive reminder ONCE
        # 7202 (en): expires in 5d -> no reminder
        # 7203 (id, member): expired 1h ago -> ban + unban + mark_removed + Indonesian expired_notice
        # 7204 (en, left): expired 1h ago -> mark_removed WITHOUT ban or expired_notice
        # 9001 & 9002 (both owners, status=member): expired 1h ago -> NEVER kicked!
        # 7205 (channel admin): expired 1h ago -> NEVER kicked!
        for uid, lang in (
            (7201, "en"),
            (7202, "en"),
            (7203, "id"),
            (7204, "en"),
            (7205, "en"),
            (9001, "ru"),
            (9002, "en"),
        ):
            h.store.record_user(uid, f"u{uid}", f"U{uid}", language_code=lang)

        with h.store._tx() as conn:
            conn.executemany(
                "INSERT INTO subscriptions(user_id, chat_id, expires_at, reminded_for, source) VALUES (?, ?, ?, NULL, 'payment')",
                [
                    (7201, ch1, now + 12 * 3600),
                    (7202, ch1, now + 5 * 86400),
                    (7203, ch1, now - 3600),
                    (7204, ch1, now - 3600),
                    (7205, ch1, now - 3600),
                    (9001, ch1, now - 3600),
                    (9002, ch1, now - 3600),
                ],
            )

        h.session.set_member(ch1, 7201, "member")
        h.session.set_member(ch1, 7202, "member")
        h.session.set_member(ch1, 7203, "member")
        h.session.set_member(ch1, 7204, "left")
        h.session.set_member(ch1, 7205, "administrator")
        h.session.set_member(ch1, 9001, "member")
        h.session.set_member(ch1, 9002, "member")

        # First sweep
        await h.access.sweep()

        # Only 7203 was banned & unbanned
        banned_uids = [int(c.method.user_id) for c in h.session.calls_of("banChatMember") if isinstance(c.method, BanChatMember)]
        unbanned_uids = [
            int(c.method.user_id) for c in h.session.calls_of("unbanChatMember") if isinstance(c.method, UnbanChatMember)
        ]
        assert banned_uids == [7203]
        assert unbanned_uids == [7203]

        # 7203 and 7204 removed from subscriptions; owners & admin untouched
        assert h.store.subscription(7203, ch1) is None
        assert h.store.subscription(7204, ch1) is None
        assert h.store.subscription(9001, ch1) is not None
        assert h.store.subscription(9002, ch1) is not None
        assert h.store.subscription(7205, ch1) is not None

        # Messages sent: reminder to 7201 (en), expired_notice to 7203 (id), NONE to 7202/7204/owners/admin
        sent_by_uid: dict[int, list[str]] = {}
        for c in h.session.calls_of("sendMessage"):
            if isinstance(c.method, SendMessage):
                sent_by_uid.setdefault(int(c.method.chat_id), []).append(c.method.text)
        assert set(sent_by_uid.keys()) == {7201, 7203}
        assert "Subscription Expiring Soon" in sent_by_uid[7201][0]
        assert "Langganan Berakhir" in sent_by_uid[7203][0]
        assert_valid_telegram_html(sent_by_uid[7201][0])
        assert_valid_telegram_html(sent_by_uid[7203][0])

        # Second sweep: reminder MUST NOT be resent (reminded_for already matches expires_at)
        h.session.clear_calls()
        await h.access.sweep()
        assert h.session.calls_of("sendMessage") == []
        assert h.session.calls_of("banChatMember") == []
    finally:
        await h.aclose()


# ===========================================================================
# 7. Rich Rendering Fallbacks, Long <tg-emoji> Captions & Malformed Callbacks
# ===========================================================================


@_async_test
async def test_rich_fallback_custom_emoji_and_button_style_send_and_edit() -> None:
    h = BotHarness()
    try:
        ch1, _ch2, _bid = h.seed_basic_catalog()
        uid = 8001

        # 1. send_rich_message & /start fallback when Telegram rejects custom_emoji_id
        def _reject_custom_emoji(method: TelegramMethod[Any], payload: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
            if isinstance(method, (SendMessage, EditMessageText, SendPhoto, EditMessageMedia)):
                raw = json.dumps(payload)
                if "tg-emoji" in raw or "icon_custom_emoji_id" in raw:
                    return 400, {"ok": False, "error_code": 400, "description": "Bad Request: CUSTOM_EMOJI_INVALID"}
            return None

        h.session.fault_hooks.append(_reject_custom_emoji)
        await h.send_text(uid, "/start", language_code="en")
        send_calls = h.session.calls_of("sendMessage")
        assert len(send_calls) == 2  # first rejected, second succeeded stripped!
        delivered_home = h.session.last_message_by_chat[uid]
        assert "<tg-emoji" not in (delivered_home.text or "")
        assert "Welcome" in (delivered_home.text or "")
        # Style preserved when only custom_emoji failed
        btns = _all_buttons(delivered_home.reply_markup)
        assert all(b.icon_custom_emoji_id is None for b in btns)
        assert btns[0].style == "primary"

        # 2. render_screen_message (editMessageText) fallback on CUSTOM_EMOJI_INVALID
        h.session.clear_calls()
        await h.click(uid, "ui:catalog", language_code="en")
        edit_calls = h.session.calls_of("editMessageText")
        assert len(edit_calls) == 2
        assert "Access Catalog" in (h.session.last_message_by_chat[uid].text or "")

        # 2b. render_screen_message (editMessageMedia) fallback on CUSTOM_EMOJI_INVALID
        h.store.set_screen_media("catalog", "en", "photo", "AgAC_FALLBACK_CAT")
        h.store.set_channel_locale(ch1, "en", media_type="photo", media_file_id="AgAC_FALLBACK_CH1")
        h.session.clear_calls()
        await h.click(uid, "ui:catalog", language_code="en")  # text -> photo (sendPhoto with fallback)
        assert len(h.session.calls_of("sendPhoto")) == 2
        h.session.clear_calls()
        await h.click(uid, f"ui:channel:{ch1}", language_code="en")  # photo -> photo (editMessageMedia with fallback)
        assert len(h.session.calls_of("editMessageMedia")) == 2
        assert "<tg-emoji" not in (h.session.last_message_by_chat[uid].caption or "")
        assert "Alpha Signals" in (h.session.last_message_by_chat[uid].caption or "")

        # Reset channel/catalog media back to text for style-rejection edit test
        h.store.set_screen_media("catalog", "en", None, None)
        h.store.set_channel_locale(ch1, "en", media_type=None, media_file_id=None)

        # 3. Switch fault hook to reject button `style` (BUTTON_INVALID) on both send & edit
        h.session.fault_hooks.clear()

        def _reject_style(method: TelegramMethod[Any], payload: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
            if isinstance(method, (SendMessage, EditMessageText)) and '"style"' in str(payload.get("reply_markup", "")):
                return 400, {"ok": False, "error_code": 400, "description": "Bad Request: BUTTON_INVALID: invalid style"}
            return None

        h.session.fault_hooks.append(_reject_style)
        h.session.clear_calls()
        await h.send_text(uid, "/start", language_code="en")
        assert len(h.session.calls_of("sendMessage")) == 2
        assert all(b.style is None for b in _all_buttons(h.session.last_message_by_chat[uid].reply_markup))

        h.session.clear_calls()
        await h.click(uid, f"ui:channel:{ch1}", language_code="en")
        assert len(h.session.calls_of("editMessageText")) == 2
        assert "Alpha Signals" in (h.session.last_message_by_chat[uid].text or "")
        assert all(b.style is None for b in _all_buttons(h.session.last_message_by_chat[uid].reply_markup))

        # 4. editMessageText "message is not modified" handled gracefully without re-sending
        h.session.fault_hooks.clear()

        def _not_modified(method: TelegramMethod[Any], _payload: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
            if isinstance(method, EditMessageText):
                return 400, {"ok": False, "error_code": 400, "description": "Bad Request: message is not modified"}
            return None

        h.session.fault_hooks.append(_not_modified)
        h.session.clear_calls()
        await h.click(uid, "ui:home", language_code="en")
        assert len(h.session.calls_of("editMessageText")) == 1
        assert h.session.calls_of("sendMessage") == []

        # 5. HTML parse error fallback on send_rich_message
        h.session.fault_hooks.clear()

        def _parse_err(method: TelegramMethod[Any], payload: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
            if isinstance(method, SendMessage) and "<b>" in payload.get("text", ""):
                return 400, {"ok": False, "error_code": 400, "description": "Bad Request: can't parse entities: Unclosed tag"}
            return None

        h.session.fault_hooks.append(_parse_err)
        h.session.clear_calls()
        msg_plain = await send_rich_message(h.bot, uid, "<b>Broken HTML")
        assert len(h.session.calls_of("sendMessage")) == 2
        assert msg_plain.text == "Broken HTML"
    finally:
        await h.aclose()


@_async_test
async def test_photo_caption_preserved_when_tg_emoji_html_exceeds_1024_bytes() -> None:
    h = BotHarness()
    try:
        uid = 8101
        # Raw HTML > 1200 bytes due to <tg-emoji> tags, but visible text is well under 1024 chars!
        rich_caption = ('<tg-emoji emoji-id="5368324170671202286">⭐</tg-emoji> ' * 25) + "<b>Welcome VIP!</b>"
        assert len(rich_caption.encode("utf-8")) > 1024
        assert visible_len(rich_caption) <= 1024

        h.store.set_screen_text("home", "en", rich_caption)
        h.store.set_screen_media("home", "en", "photo", "AgAC_LONG_HTML_CAPTION")

        await h.send_text(uid, "/start", language_code="en")
        assert len(h.session.calls_of("sendPhoto")) == 1
        assert h.session.calls_of("sendMessage") == []
        photo_call = h.session.last_call("sendPhoto").method
        assert isinstance(photo_call, SendPhoto)
        assert photo_call.caption == rich_caption

        # Conversely, when visible_len(text) > 1024, degrades cleanly to sendMessage
        h.session.clear_calls()
        too_long_visible = "A" * 1100
        await send_rich_message(h.bot, uid, too_long_visible, media_type="photo", media_file_id="AgAC_TOO_LONG")
        assert h.session.calls_of("sendPhoto") == []
        assert len(h.session.calls_of("sendMessage")) == 1
    finally:
        await h.aclose()


@_async_test
async def test_malformed_callback_data_never_raises_unhandled_exceptions() -> None:
    h = BotHarness()
    try:
        uid = 8201
        await h.send_text(uid, "/start", language_code="en")

        malformed_callbacks = [
            "ui:channel:abc",
            "ui:bundle:xyz",
            "buy:ch:bad:30",
            "buy:bd:bad:30",
            "buy:bad",
            "ui:trial:CODE:bad",
            "ui:trial:ONLYTWO",
            "access:bad",
            "ui:setlang:xx",
            "ui:promo:ch:bad",
            "ui:promo:clear:ch:bad",
        ]
        for cb_data in malformed_callbacks:
            # None of these may raise any unhandled exception through real Dispatcher.feed_update
            await h.click(uid, cb_data, language_code="en")

        # Verify expected alert responses were produced for key malformed callbacks
        answers = [
            c.method.text
            for c in h.session.calls_of("answerCallbackQuery")
            if isinstance(c.method, AnswerCallbackQuery) and c.method.text
        ]
        assert tr("en", "invalid_channel") in answers
        assert tr("en", "bundle_unavailable") in answers
        assert tr("en", "invalid_tariff") in answers
    finally:
        await h.aclose()
