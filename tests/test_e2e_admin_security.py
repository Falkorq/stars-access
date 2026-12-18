"""Comprehensive async E2E Admin & Security test suite driving the real aiogram Dispatcher."""
from __future__ import annotations

import asyncio
import csv
import functools
import io
import time
from collections.abc import AsyncGenerator, Callable
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any, TypeVar

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.fsm.storage.base import StorageKey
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
    RefundStarPayment,
    SendAnimation,
    SendDocument,
    SendInvoice,
    SendMessage,
    SendPhoto,
    SendVideo,
    SetMyCommands,
    TelegramMethod,
    UnbanChatMember,
)
from aiogram.methods.base import TelegramType
from aiogram.types import (
    AcceptedGiftTypes,
    Animation,
    BufferedInputFile,
    CallbackQuery,
    Chat,
    ChatFullInfo,
    ChatInviteLink,
    ChatMember,
    ChatMemberAdministrator,
    ChatMemberLeft,
    ChatMemberMember,
    Document,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaAnimation,
    InputMediaPhoto,
    InputMediaVideo,
    Message,
    MessageEntity,
    MessageOriginChannel,
    PhotoSize,
    Update,
    User,
    Video,
)

from bot import admin_ops, translator
from bot.access import Access
from bot.admin import AdminState, build_admin_router
from bot.admin_custom import CustomState
from bot.admin_ops import OpsState
from bot.analytics import PERIODS
from bot.i18n import LANGUAGE_SHORT, LANGUAGES
from bot.payments import build_payment_router
from bot.store import Store
from bot.user import build_user_router

BOT_TOKEN = "123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11"
BOT_ID = 123456
BOT_USERNAME = "stars_e2e_bot"
OWNER_1 = 1001
OWNER_2 = 2002
OWNERS = frozenset({OWNER_1, OWNER_2})
NON_OWNER = 9999
SAMPLE_EMOJI_ID = "5368324170671202286"
SAMPLE_EMOJI_ID_2 = "5368324170671202299"

TMethod = TypeVar("TMethod", bound=TelegramMethod[Any])


def _async_test(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Run an async test function via asyncio.run without requiring pytest-asyncio."""

    @functools.wraps(fn)
    def _wrapper(*args: Any, **kwargs: Any) -> Any:
        return asyncio.run(fn(*args, **kwargs))

    return _wrapper


class _HTMLBalanceChecker(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        assert self.stack and self.stack[-1] == tag, (
            f"Unbalanced HTML closing tag </{tag}>; open stack={self.stack}"
        )
        self.stack.pop()


def assert_html_balanced(text: str) -> None:
    checker = _HTMLBalanceChecker()
    checker.feed(text)
    assert checker.stack == [], f"Unclosed HTML tags: {checker.stack} in {text!r}"


def assert_callback_lengths(markup: InlineKeyboardMarkup | None) -> None:
    if not markup:
        return
    for row in markup.inline_keyboard:
        for btn in row:
            if btn.callback_data is not None:
                assert len(btn.callback_data.encode("utf-8")) <= 64, f"Callback > 64 bytes: {btn.callback_data}"


def all_buttons(markup: InlineKeyboardMarkup | None) -> list[InlineKeyboardButton]:
    if not markup:
        return []
    return [btn for row in markup.inline_keyboard for btn in row]


def all_callbacks(markup: InlineKeyboardMarkup | None) -> list[str]:
    return [btn.callback_data for btn in all_buttons(markup) if btn.callback_data is not None]


def _make_photo(file_id: str = "photo_file_1") -> list[PhotoSize]:
    return [PhotoSize(file_id=file_id, file_unique_id=f"u_{file_id}", width=800, height=600)]


def _make_video(file_id: str = "video_file_1") -> Video:
    return Video(file_id=file_id, file_unique_id=f"u_{file_id}", width=1280, height=720, duration=15)


def _make_animation(file_id: str = "anim_file_1") -> Animation:
    return Animation(file_id=file_id, file_unique_id=f"u_{file_id}", width=480, height=480, duration=3)


class MockTelegramSession(BaseSession):
    """In-memory BaseSession intercepting Telegram Bot API calls cleanly."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[TelegramMethod[Any]] = []
        self.chats: dict[int, ChatFullInfo] = {}
        self.members: dict[tuple[int, int], ChatMember] = {}
        self.messages: dict[tuple[int, int], Message] = {}
        self.last_message_by_chat: dict[int, Message] = {}
        self.error_hook: Callable[[TelegramMethod[Any]], Exception | None] | None = None
        self._next_msg_id = 100
        self.bot_user = User(id=BOT_ID, is_bot=True, first_name="StarsBot", username=BOT_USERNAME)

    def clear(self) -> None:
        self.calls.clear()

    def calls_of(self, method_type: type[TMethod]) -> list[TMethod]:
        return [c for c in self.calls if isinstance(c, method_type)]

    def register_channel(
        self,
        chat_id: int,
        title: str,
        *,
        chat_type: str = "channel",
        username: str | None = None,
        bot_can_invite: bool = True,
        bot_can_restrict: bool = True,
    ) -> None:
        self.chats[int(chat_id)] = ChatFullInfo(
            id=int(chat_id),
            type=chat_type,
            title=title,
            username=username,
            accent_color_id=0,
            max_reaction_count=11,
            accepted_gift_types=AcceptedGiftTypes(
                unlimited_gifts=False,
                limited_gifts=False,
                unique_gifts=False,
                premium_subscription=False,
                gifts_from_channels=False,
            ),
        )
        self.members[(int(chat_id), BOT_ID)] = ChatMemberAdministrator(
            user=self.bot_user,
            can_be_edited=False,
            is_anonymous=False,
            can_manage_chat=True,
            can_delete_messages=True,
            can_manage_video_chats=False,
            can_restrict_members=bot_can_restrict,
            can_promote_members=False,
            can_change_info=False,
            can_invite_users=bot_can_invite,
            can_post_stories=False,
            can_edit_stories=False,
            can_delete_stories=False,
            can_send_welcome_messages=False,
        )

    def set_member(self, chat_id: int, user_id: int, status: str = "member") -> None:
        user = User(id=int(user_id), is_bot=False, first_name=f"User{user_id}")
        if status == "member":
            self.members[(int(chat_id), int(user_id))] = ChatMemberMember(user=user)
        else:
            self.members[(int(chat_id), int(user_id))] = ChatMemberLeft(user=user)

    def _next_id(self) -> int:
        self._next_msg_id += 1
        return self._next_msg_id

    def _store_msg(self, bot: Bot, msg: Message) -> Message:
        bound = msg.as_(bot)
        self.messages[(int(bound.chat.id), int(bound.message_id))] = bound
        self.last_message_by_chat[int(bound.chat.id)] = bound
        return bound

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

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[TelegramType],
        timeout: int | None = None,
    ) -> Any:
        self.calls.append(method)
        if self.error_hook is not None:
            exc = self.error_hook(method)
            if exc is not None:
                raise exc

        now = datetime.now(UTC)

        if isinstance(method, GetMe):
            return self.bot_user

        if isinstance(method, GetChat):
            cid = int(method.chat_id)
            if cid not in self.chats:
                raise TelegramBadRequest(method=method, message="Bad Request: chat not found")
            return self.chats[cid]

        if isinstance(method, GetChatMember):
            key = (int(method.chat_id), int(method.user_id))
            if key in self.members:
                return self.members[key]
            return ChatMemberLeft(user=User(id=int(method.user_id), is_bot=False, first_name="Member"))

        if isinstance(method, SendMessage):
            cid = int(method.chat_id)
            msg = Message(
                message_id=self._next_id(),
                date=now,
                chat=Chat(id=cid, type="private" if cid > 0 else "supergroup"),
                from_user=self.bot_user,
                text=method.text,
                reply_markup=method.reply_markup if isinstance(method.reply_markup, InlineKeyboardMarkup) else None,
            )
            return self._store_msg(bot, msg)

        if isinstance(method, SendPhoto):
            cid = int(method.chat_id)
            fid = method.photo if isinstance(method.photo, str) else "uploaded_photo"
            msg = Message(
                message_id=self._next_id(),
                date=now,
                chat=Chat(id=cid, type="private"),
                from_user=self.bot_user,
                photo=_make_photo(fid),
                caption=method.caption,
                reply_markup=method.reply_markup if isinstance(method.reply_markup, InlineKeyboardMarkup) else None,
            )
            return self._store_msg(bot, msg)

        if isinstance(method, SendVideo):
            cid = int(method.chat_id)
            fid = method.video if isinstance(method.video, str) else "uploaded_video"
            msg = Message(
                message_id=self._next_id(),
                date=now,
                chat=Chat(id=cid, type="private"),
                from_user=self.bot_user,
                video=_make_video(fid),
                caption=method.caption,
                reply_markup=method.reply_markup if isinstance(method.reply_markup, InlineKeyboardMarkup) else None,
            )
            return self._store_msg(bot, msg)

        if isinstance(method, SendAnimation):
            cid = int(method.chat_id)
            fid = method.animation if isinstance(method.animation, str) else "uploaded_anim"
            msg = Message(
                message_id=self._next_id(),
                date=now,
                chat=Chat(id=cid, type="private"),
                from_user=self.bot_user,
                animation=_make_animation(fid),
                caption=method.caption,
                reply_markup=method.reply_markup if isinstance(method.reply_markup, InlineKeyboardMarkup) else None,
            )
            return self._store_msg(bot, msg)

        if isinstance(method, SendDocument):
            cid = int(method.chat_id)
            fname = method.document.filename if isinstance(method.document, BufferedInputFile) else "doc.bin"
            msg = Message(
                message_id=self._next_id(),
                date=now,
                chat=Chat(id=cid, type="private"),
                from_user=self.bot_user,
                document=Document(file_id=f"doc_{fname}", file_unique_id=f"udoc_{fname}", file_name=fname),
                caption=method.caption,
                reply_markup=method.reply_markup if isinstance(method.reply_markup, InlineKeyboardMarkup) else None,
            )
            return self._store_msg(bot, msg)

        if isinstance(method, EditMessageText):
            cid = int(method.chat_id or 0)
            mid = int(method.message_id or self._next_id())
            msg = Message(
                message_id=mid,
                date=now,
                chat=Chat(id=cid, type="private" if cid > 0 else "supergroup"),
                from_user=self.bot_user,
                text=method.text,
                reply_markup=method.reply_markup if isinstance(method.reply_markup, InlineKeyboardMarkup) else None,
            )
            return self._store_msg(bot, msg)

        if isinstance(method, EditMessageMedia):
            cid = int(method.chat_id or 0)
            mid = int(method.message_id or self._next_id())
            kwargs: dict[str, Any] = {
                "message_id": mid,
                "date": now,
                "chat": Chat(id=cid, type="private"),
                "from_user": self.bot_user,
                "reply_markup": method.reply_markup if isinstance(method.reply_markup, InlineKeyboardMarkup) else None,
            }
            media = method.media
            if isinstance(media, InputMediaPhoto):
                kwargs["photo"] = _make_photo(str(media.media))
                kwargs["caption"] = media.caption
            elif isinstance(media, InputMediaVideo):
                kwargs["video"] = _make_video(str(media.media))
                kwargs["caption"] = media.caption
            elif isinstance(media, InputMediaAnimation):
                kwargs["animation"] = _make_animation(str(media.media))
                kwargs["caption"] = media.caption
            return self._store_msg(bot, Message(**kwargs))

        if isinstance(method, DeleteMessage):
            self.messages.pop((int(method.chat_id), int(method.message_id)), None)
            return True

        if isinstance(method, CreateChatInviteLink):
            return ChatInviteLink(
                invite_link=f"https://t.me/+inv_{abs(int(method.chat_id))}",
                creator=self.bot_user,
                creates_join_request=True,
                is_primary=False,
                is_revoked=False,
                name=method.name,
            )

        if isinstance(method, SendInvoice):
            cid = int(method.chat_id)
            msg = Message(
                message_id=self._next_id(),
                date=now,
                chat=Chat(id=cid, type="private"),
                from_user=self.bot_user,
                text=method.title,
            )
            return self._store_msg(bot, msg)

        if isinstance(
            method,
            (
                AnswerCallbackQuery,
                AnswerPreCheckoutQuery,
                ApproveChatJoinRequest,
                BanChatMember,
                DeclineChatJoinRequest,
                RefundStarPayment,
                SetMyCommands,
                UnbanChatMember,
            ),
        ):
            return True

        return True


class BotHarness:
    """Full E2E harness wiring the real Dispatcher, Store, Access, and all 4 routers."""

    def __init__(self, owners: frozenset[int] = OWNERS) -> None:
        self.store = Store(":memory:")
        self.session = MockTelegramSession()
        self.bot = Bot(
            token=BOT_TOKEN,
            session=self.session,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        self.access = Access(self.bot, self.store, owners)
        self.dp = Dispatcher()
        self.dp.include_router(self.access.router)
        self.dp.include_router(build_payment_router(self.store, self.access, owners))
        self.dp.include_router(build_admin_router(owners, self.store, self.access))
        self.dp.include_router(build_user_router(self.store, self.access, owners))
        self._update_id = 0
        self._in_msg_id = 10_000

    async def close(self) -> None:
        await self.bot.session.close()
        self.store.close()

    def _next_update_id(self) -> int:
        self._update_id += 1
        return self._update_id

    def _next_in_msg_id(self) -> int:
        self._in_msg_id += 1
        return self._in_msg_id

    def fsm(self, user_id: int, chat_id: int | None = None) -> FSMContext:
        cid = user_id if chat_id is None else chat_id
        return FSMContext(
            storage=self.dp.storage,
            key=StorageKey(bot_id=self.bot.id, chat_id=cid, user_id=user_id),
        )

    async def get_state(self, user_id: int, chat_id: int | None = None) -> str | None:
        return await self.fsm(user_id, chat_id).get_state()

    async def set_state(self, user_id: int, state: State | str | None, chat_id: int | None = None) -> None:
        await self.fsm(user_id, chat_id).set_state(state)

    async def send_message(
        self,
        user_id: int,
        text: str | None = None,
        *,
        chat_id: int | None = None,
        chat_type: str = "private",
        username: str | None = None,
        first_name: str = "Tester",
        language_code: str = "en",
        entities: list[MessageEntity] | None = None,
        forward_origin: MessageOriginChannel | None = None,
        photo: list[PhotoSize] | None = None,
        video: Video | None = None,
        animation: Animation | None = None,
        caption: str | None = None,
        caption_entities: list[MessageEntity] | None = None,
    ) -> Any:
        cid = user_id if chat_id is None else chat_id
        msg = Message(
            message_id=self._next_in_msg_id(),
            date=datetime.now(UTC),
            chat=Chat(id=cid, type=chat_type),
            from_user=User(
                id=user_id,
                is_bot=False,
                first_name=first_name,
                username=username,
                language_code=language_code,
            ),
            text=text,
            entities=entities,
            forward_origin=forward_origin,
            photo=photo,
            video=video,
            animation=animation,
            caption=caption,
            caption_entities=caption_entities,
        )
        upd = Update(update_id=self._next_update_id(), message=msg)
        return await self.dp.feed_update(self.bot, upd)

    async def click(
        self,
        user_id: int,
        data: str,
        *,
        chat_id: int | None = None,
        chat_type: str = "private",
        message: Message | None = None,
        username: str | None = None,
        first_name: str = "Tester",
        language_code: str = "en",
    ) -> Any:
        cid = user_id if chat_id is None else chat_id
        if message is None:
            existing = self.session.last_message_by_chat.get(cid)
            if existing is not None and existing.chat.type == chat_type:
                message = existing
            else:
                message = Message(
                    message_id=self._next_in_msg_id(),
                    date=datetime.now(UTC),
                    chat=Chat(id=cid, type=chat_type),
                    from_user=self.session.bot_user,
                    text="Panel",
                ).as_(self.bot)
        query = CallbackQuery(
            id=f"cb_{self._next_update_id()}",
            from_user=User(
                id=user_id,
                is_bot=False,
                first_name=first_name,
                username=username,
                language_code=language_code,
            ),
            chat_instance=f"ci_{cid}",
            message=message,
            data=data,
        )
        upd = Update(update_id=self._next_update_id(), callback_query=query)
        return await self.dp.feed_update(self.bot, upd)

    def last_view(self, chat_id: int) -> tuple[str, InlineKeyboardMarkup | None]:
        """Return (text_or_caption, markup) of the latest rendered message in chat_id."""
        msg = self.session.last_message_by_chat[chat_id]
        return (msg.text if msg.text is not None else (msg.caption or "")), msg.reply_markup


def _install_fake_google_translate(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, str]]:
    """Patch bot.translator._translate_google so translate_to_all runs real token protection offline.

    When target == 'ar', simulates Arabic-Indic digit '٠' mangling of sentinel ZXQ0ZXQ
    and injects raw '&', '<', '>' characters into translated prose.
    """
    monkeypatch.delenv("DEEPL_API_KEY", raising=False)
    seen: list[tuple[str, str, str]] = []

    async def _fake_google(_session: Any, text: str, source: str, target: str) -> str:
        seen.append((source, target, text))
        if target == "ar":
            # Mangle sentinel token ZXQ0ZXQ using Arabic-Indic digit ٠ and bidi/spaces
            mangled = text.replace("ZXQ0ZXQ", "zxq \u200f٠ zxq")
            if "ZXQ" in text:
                return f"[AR & <VIP>] {mangled}"
            return f"AR {mangled}"
        return f"[{target.upper()}] {text}"

    monkeypatch.setattr(translator, "_translate_google", _fake_google)
    return seen


# ==============================================================================
# 1. Multi-owner access & strict security isolation
# ==============================================================================


@_async_test
async def test_multi_owner_access_and_all_sections() -> None:
    h = BotHarness()
    try:
        sections = [
            ("adm:list", "Каналы"),
            ("adm:bd:list", "VIP-пакеты"),
            ("adm:add", "Добавление канала"),
            ("adm:custom", "Кастомизация интерфейса"),
            ("adm:stats", "Обзор статистики"),
            ("adm:usr:menu", "Управление подписчиками"),
            ("adm:prm:list", "Промокоды"),
            ("adm:ref:menu", "Реферальная программа"),
            ("adm:bc:menu", "Рассылки по сегментам"),
            ("adm:cfg:menu", "Владельцев в .env: <b>2</b>"),
            ("adm:menu", "Панель владельца"),
        ]
        for owner_id in (OWNER_1, OWNER_2):
            h.session.clear()
            await h.send_message(owner_id, "/admin")
            text, markup = h.last_view(owner_id)
            assert "Панель владельца" in text
            assert_html_balanced(text)
            assert_callback_lengths(markup)

            for cb, expected_substr in sections:
                await h.click(owner_id, cb)
                sec_text, sec_markup = h.last_view(owner_id)
                assert expected_substr in sec_text, f"Owner {owner_id} on {cb}: missing {expected_substr!r}"
                assert_html_balanced(sec_text)
                assert_callback_lengths(sec_markup)
    finally:
        await h.close()


@_async_test
async def test_owner_in_group_and_supergroup_gets_no_admin_response() -> None:
    h = BotHarness()
    try:
        for cid, ctype in ((-500001, "group"), (-100500001, "supergroup")):
            h.session.clear()
            await h.send_message(OWNER_1, "/admin", chat_id=cid, chat_type=ctype)
            assert h.session.calls == [], f"Admin responded in {ctype}!"

            await h.click(OWNER_1, "adm:menu", chat_id=cid, chat_type=ctype)
            await h.click(OWNER_1, "adm:stats", chat_id=cid, chat_type=ctype)
            assert h.session.calls == [], f"Admin callback responded in {ctype}!"
    finally:
        await h.close()


@_async_test
async def test_non_owner_blocked_from_admin_and_cancel_hits_user_flow() -> None:
    h = BotHarness()
    try:
        # Non-owner /admin gets ZERO response
        h.session.clear()
        await h.send_message(NON_OWNER, "/admin")
        assert h.session.calls == []

        # Non-owner clicking all admin callbacks gets ZERO response
        admin_cbs = [
            "adm:menu",
            "adm:stats",
            "adm:usr:menu",
            "adm:prm:list",
            "adm:custom",
            "adm:cfg:menu",
            "adm:bc:menu",
            "adm:bd:list",
            "adm:add",
            "adm:list",
            "adm:ref:menu",
            "adm:stcsv:pay",
            "adm:cfg:tog:notify_new_user",
            "adm:cfg:cmds",
            "adm:scr:home:en",
            "adm:btn:nav_catalog:en",
            "adm:usr:rf:9999:1",
            "adm:bc:go",
        ]
        for cb in admin_cbs:
            h.session.clear()
            await h.click(NON_OWNER, cb)
            assert h.session.calls == [], f"Non-owner got response for {cb}: {h.session.calls}"
        assert h.store.get_bool_setting("notify_new_user", False) is False

        # Non-owner /cancel hits user cancel, NOT admin panel
        h.session.clear()
        await h.send_message(NON_OWNER, "/cancel", language_code="en")
        sent = h.session.calls_of(SendMessage)
        assert len(sent) == 1
        assert sent[0].text == "Action cancelled."
        assert sent[0].reply_markup is None

        # Contrast: Owner 1 /cancel opens admin panel
        h.session.clear()
        await h.send_message(OWNER_1, "/cancel")
        owner_sent = h.session.calls_of(SendMessage)
        assert len(owner_sent) == 1
        assert "Панель владельца" in owner_sent[0].text
    finally:
        await h.close()


@_async_test
async def test_non_owner_isolated_from_owner_admin_fsm_states() -> None:
    h = BotHarness()
    try:
        h.session.register_channel(-100999888, "Secret Channel")
        h.store.add_channel(-100999888, "Secret Channel")

        # Drive Owner 1 into multiple real admin FSM states via callbacks
        admin_fsm_entries: list[tuple[Callable[[], Any], str, str]] = [
            (lambda: h.click(OWNER_1, "adm:add"), AdminState.ADD_CHANNEL.state, "-100999777"),
            (lambda: h.click(OWNER_1, "adm:tariffs:-100999888"), AdminState.TARIFFS.state, "30=150"),
            (lambda: h.click(OWNER_1, "adm:chm:-100999888:en"), AdminState.CHANNEL_MEDIA.state, "hello"),
            (lambda: h.click(OWNER_1, "adm:ref:days"), OpsState.REF_DAYS.state, "99"),
            (lambda: h.click(OWNER_1, "adm:cfg:rate"), OpsState.CFG_RATE.state, "0.5"),
            (lambda: h.click(OWNER_1, "adm:scrt:home:en"), CustomState.SCREEN_TEXT.state, "Hacked home!"),
            (lambda: h.click(OWNER_1, "adm:btnt:nav_catalog:en"), CustomState.BUTTON_TEXT.state, "Hacked btn"),
        ]
        for enter_fn, expected_state, payload in admin_fsm_entries:
            await enter_fn()
            assert await h.get_state(OWNER_1) == expected_state

            h.session.clear()
            await h.send_message(NON_OWNER, payload)
            assert h.session.calls == [], f"Non-owner leaked reply while owner in {expected_state}"
            assert await h.get_state(OWNER_1) == expected_state

        # Also enter OpsState.PROMO_VALUE properly through the promo wizard
        await h.click(OWNER_1, "adm:prm:new")
        await h.click(OWNER_1, "adm:prm:kind:percent")
        await h.click(OWNER_1, "adm:prm:sc:all:0")
        await h.send_message(OWNER_1, "SAFE10")
        assert await h.get_state(OWNER_1) == OpsState.PROMO_VALUE.state
        h.session.clear()
        await h.send_message(NON_OWNER, "50")
        assert h.session.calls == []
        assert await h.get_state(OWNER_1) == OpsState.PROMO_VALUE.state

        # Defense-in-depth: even if NON_OWNER's own FSM key is forcibly placed into admin states,
        # owner_filter / owner_msg blocks NON_OWNER from triggering any admin handler.
        forced_states = [
            AdminState.ADD_CHANNEL,
            AdminState.CHANNEL_MEDIA,
            OpsState.PROMO_VALUE,
            OpsState.REF_DAYS,
            CustomState.SCREEN_TEXT,
        ]
        for st in forced_states:
            await h.set_state(NON_OWNER, st)
            h.session.clear()
            await h.send_message(NON_OWNER, "42")
            await h.send_message(NON_OWNER, photo=_make_photo("non_owner_ph"))
            assert h.session.calls == [], f"Non-owner triggered admin handler in forced state {st}"

        # Verify no unauthorized DB mutations happened
        assert h.store.screen("home", "en") is None
        assert h.store.button("nav_catalog", "en") is None
        assert h.store.get_int_setting("ref_reward_days") == 7
    finally:
        await h.close()


# ==============================================================================
# 2. Channel management & 8-language localization
# ==============================================================================


@_async_test
async def test_channel_crud_tariffs_visibility_emoji_style_and_delete() -> None:
    h = BotHarness()
    try:
        cid_fwd = -1001112223334
        cid_num = -1001234567890
        h.session.register_channel(cid_fwd, "Forwarded VIP")
        h.session.register_channel(cid_num, "Numeric Alpha")

        # Start add channel -> send invalid plain text -> verify format hint + cancel button
        await h.click(OWNER_1, "adm:add")
        assert await h.get_state(OWNER_1) == AdminState.ADD_CHANNEL.state
        h.session.clear()
        await h.send_message(OWNER_1, "just some text")
        sent = h.session.calls_of(SendMessage)
        assert len(sent) == 1
        assert "-1001234567890" in sent[0].text
        assert "adm:list" in all_callbacks(sent[0].reply_markup)
        assert await h.get_state(OWNER_1) == AdminState.ADD_CHANNEL.state

        # Add via forwarded channel post
        fwd_origin = MessageOriginChannel(
            date=datetime.now(UTC),
            chat=Chat(id=cid_fwd, type="channel", title="Forwarded VIP"),
            message_id=77,
        )
        await h.send_message(OWNER_1, "post text", forward_origin=fwd_origin)
        assert await h.get_state(OWNER_1) is None
        ch_fwd = h.store.channel(cid_fwd)
        assert ch_fwd is not None and ch_fwd.title == "Forwarded VIP" and not ch_fwd.enabled

        # Add via numeric ID
        await h.click(OWNER_1, "adm:add")
        await h.send_message(OWNER_1, str(cid_num))
        assert await h.get_state(OWNER_1) is None
        ch_num = h.store.channel(cid_num)
        assert ch_num is not None and ch_num.title == "Numeric Alpha" and not ch_num.enabled

        # Toggle visibility blocked without tariffs
        h.session.clear()
        await h.click(OWNER_1, f"adm:toggle:{cid_num}")
        ans = h.session.calls_of(AnswerCallbackQuery)[-1]
        assert ans.show_alert is True
        assert "тариф" in (ans.text or "").lower()
        assert h.store.channel(cid_num).enabled is False

        # Set tariffs: invalid then valid
        await h.click(OWNER_1, f"adm:tariffs:{cid_num}")
        assert await h.get_state(OWNER_1) == AdminState.TARIFFS.state
        for bad_tariff in ("bad", "0=10", "7=10001", "7=10, 7=20"):
            h.session.clear()
            await h.send_message(OWNER_1, bad_tariff)
            assert await h.get_state(OWNER_1) == AdminState.TARIFFS.state
            assert f"adm:channel:{cid_num}" in all_callbacks(h.session.calls_of(SendMessage)[-1].reply_markup)

        await h.send_message(OWNER_1, "7=50, 30=150, 90=400")
        assert await h.get_state(OWNER_1) is None
        assert h.store.channel(cid_num).prices == {7: 50, 30: 150, 90: 400}

        # Toggle visibility now succeeds
        await h.click(OWNER_1, f"adm:toggle:{cid_num}")
        assert h.store.channel(cid_num).enabled is True
        await h.click(OWNER_1, f"adm:toggle:{cid_num}")
        assert h.store.channel(cid_num).enabled is False
        await h.click(OWNER_1, f"adm:toggle:{cid_num}")
        assert h.store.channel(cid_num).enabled is True

        # Custom emoji: invalid, set via entity, clear via '-'
        await h.click(OWNER_1, f"adm:che:{cid_num}")
        assert await h.get_state(OWNER_1) == AdminState.CHANNEL_EMOJI.state
        await h.send_message(OWNER_1, "not_an_emoji")
        assert await h.get_state(OWNER_1) == AdminState.CHANNEL_EMOJI.state

        await h.send_message(
            OWNER_1,
            "⭐",
            entities=[MessageEntity(type="custom_emoji", offset=0, length=1, custom_emoji_id=SAMPLE_EMOJI_ID)],
        )
        assert await h.get_state(OWNER_1) is None
        assert h.store.channel(cid_num).icon_emoji_id == SAMPLE_EMOJI_ID

        await h.click(OWNER_1, f"adm:che:{cid_num}")
        await h.send_message(OWNER_1, "-")
        assert await h.get_state(OWNER_1) is None
        assert h.store.channel(cid_num).icon_emoji_id is None

        # Button styles
        for style_arg, expected in (("primary", "primary"), ("success", "success"), ("danger", "danger"), ("none", None)):
            await h.click(OWNER_1, f"adm:chs:{cid_num}:{style_arg}")
            assert h.store.channel(cid_num).button_style == expected

        # Delete confirm & execute
        await h.click(OWNER_1, f"adm:chdel:{cid_fwd}")
        del_text, del_markup = h.last_view(OWNER_1)
        assert "Удалить канал" in del_text
        assert f"adm:chdelc:{cid_fwd}" in all_callbacks(del_markup)

        await h.click(OWNER_1, f"adm:chdelc:{cid_fwd}")
        assert h.store.channel(cid_fwd) is None
        assert h.store.channel(cid_num) is not None
    finally:
        await h.close()


@_async_test
async def test_channel_8lang_localization_media_autotranslate_and_preview(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_fake_google_translate(monkeypatch)
    h = BotHarness()
    try:
        cid = -1001234567890
        h.store.add_channel(cid, "Alpha Signals")
        h.store.update_channel(cid, description="Base desc", prices={30: 150}, enabled=True)

        # Open Indonesian & Arabic localization screens and verify 4+4 language button rows
        for lang in ("id", "ar"):
            await h.click(OWNER_1, f"adm:chloc:{cid}:{lang}")
            text, markup = h.last_view(OWNER_1)
            assert_html_balanced(text)
            assert markup is not None
            assert len(markup.inline_keyboard[0]) == 4
            assert len(markup.inline_keyboard[1]) == 4
            lang_labels = [b.text.split()[0] for b in markup.inline_keyboard[0] + markup.inline_keyboard[1]]
            assert lang_labels == [LANGUAGE_SHORT[c] for c in LANGUAGES]

        # Edit Indonesian title & description (with <tg-emoji> and bold)
        await h.click(OWNER_1, f"adm:cht:{cid}:id")
        await h.send_message(OWNER_1, "Sinyal VIP")
        assert h.store.channel_locale(cid, "id").title == "Sinyal VIP"

        await h.click(OWNER_1, f"adm:chd:{cid}:id")
        desc_text = "⭐ Akses VIP eksklusif"
        await h.send_message(
            OWNER_1,
            desc_text,
            entities=[
                MessageEntity(type="custom_emoji", offset=0, length=1, custom_emoji_id=SAMPLE_EMOJI_ID),
                MessageEntity(type="bold", offset=2, length=9),
            ],
        )
        loc_id = h.store.channel_locale(cid, "id")
        assert loc_id is not None and loc_id.description is not None
        assert f'<tg-emoji emoji-id="{SAMPLE_EMOJI_ID}">⭐</tg-emoji>' in loc_id.description
        assert "<b>Akses VIP</b>" in loc_id.description

        # Upload photo/video/animation + test wrong text in CHANNEL_MEDIA state
        await h.click(OWNER_1, f"adm:chm:{cid}:id")
        assert await h.get_state(OWNER_1) == AdminState.CHANNEL_MEDIA.state
        h.session.clear()
        await h.send_message(OWNER_1, "wrong text instead of media")
        assert await h.get_state(OWNER_1) == AdminState.CHANNEL_MEDIA.state
        assert "фото, видео или GIF" in h.session.calls_of(SendMessage)[-1].text

        await h.send_message(OWNER_1, photo=_make_photo("ch_photo_id"))
        assert await h.get_state(OWNER_1) is None
        assert h.store.channel_locale(cid, "id").media_type == "photo"
        assert h.store.channel_locale(cid, "id").media_file_id == "ch_photo_id"

        await h.click(OWNER_1, f"adm:chm:{cid}:ar")
        await h.send_message(OWNER_1, video=_make_video("ch_video_ar"))
        assert h.store.channel_locale(cid, "ar").media_type == "video"
        assert h.store.channel_locale(cid, "ar").media_file_id == "ch_video_ar"

        await h.click(OWNER_1, f"adm:chm:{cid}:en")
        await h.send_message(OWNER_1, animation=_make_animation("ch_anim_en"))
        assert h.store.channel_locale(cid, "en").media_type == "animation"
        assert h.store.channel_locale(cid, "en").media_file_id == "ch_anim_en"

        # Copy media from 'id' to all 8 languages
        await h.click(OWNER_1, f"adm:chmc:{cid}:id")
        for code in LANGUAGES:
            loc = h.store.channel_locale(cid, code)
            assert loc is not None
            assert (loc.media_type, loc.media_file_id) == ("photo", "ch_photo_id")

        # Autotranslate from 'id' to all 7 other languages (including Arabic with ٠ and & < >)
        await h.click(OWNER_1, f"adm:cha:{cid}:id")
        for code in LANGUAGES:
            if code == "id":
                continue
            loc = h.store.channel_locale(cid, code)
            assert loc is not None and loc.title and loc.description
            assert f'<tg-emoji emoji-id="{SAMPLE_EMOJI_ID}">⭐</tg-emoji>' in loc.description
            assert "<b>" in loc.description and "</b>" in loc.description
            assert_html_balanced(loc.description)

        ar_loc = h.store.channel_locale(cid, "ar")
        assert ar_loc is not None and ar_loc.description is not None
        assert "&amp;" in ar_loc.description and "&lt;VIP&gt;" in ar_loc.description
        assert "zxq" not in ar_loc.description.lower()

        # Live preview for Arabic renders with photo, localized text, and close preview button
        h.session.clear()
        await h.click(OWNER_1, f"adm:chp:{cid}:ar")
        photo_calls = h.session.calls_of(SendPhoto)
        assert len(photo_calls) == 1
        assert photo_calls[0].photo == "ch_photo_id"
        assert_html_balanced(photo_calls[0].caption or "")
        assert f"adm:chloc:{cid}:ar" in all_callbacks(photo_calls[0].reply_markup)

        # Remove media for Arabic only
        await h.click(OWNER_1, f"adm:chmd:{cid}:ar")
        assert h.store.channel_locale(cid, "ar").media_file_id is None
        assert h.store.channel_locale(cid, "id").media_file_id == "ch_photo_id"
    finally:
        await h.close()


# ==============================================================================
# 3. VIP Bundle management & 8-language localization
# ==============================================================================


@_async_test
async def test_vip_bundle_crud_and_8lang_localization(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_google_translate(monkeypatch)
    h = BotHarness()
    try:
        c1, c2 = -100201, -100202
        h.store.add_channel(c1, "Channel One")
        h.store.add_channel(c2, "Channel Two")

        # Create bundle
        await h.click(OWNER_1, "adm:bd:list")
        await h.click(OWNER_1, "adm:bd:add")
        assert await h.get_state(OWNER_1) == AdminState.BUNDLE_ADD.state
        await h.send_message(OWNER_1, "VIP All Access")
        assert await h.get_state(OWNER_1) is None

        bundles = h.store.bundles(include_hidden=True)
        assert len(bundles) == 1
        bid = bundles[0].id

        # Toggle enabled blocked without channels or tariffs
        h.session.clear()
        await h.click(OWNER_1, f"adm:bd:tog:{bid}")
        assert h.session.calls_of(AnswerCallbackQuery)[-1].show_alert is True
        assert h.store.bundle(bid).enabled is False

        # Toggle channels in and out
        await h.click(OWNER_1, f"adm:bd:ch:{bid}")
        await h.click(OWNER_1, f"adm:bd:tch:{bid}:{c1}")
        await h.click(OWNER_1, f"adm:bd:tch:{bid}:{c2}")
        assert set(h.store.bundle(bid).channel_ids) == {c1, c2}
        await h.click(OWNER_1, f"adm:bd:tch:{bid}:{c2}")
        assert h.store.bundle(bid).channel_ids == (c1,)
        await h.click(OWNER_1, f"adm:bd:tch:{bid}:{c2}")
        assert set(h.store.bundle(bid).channel_ids) == {c1, c2}

        # Still blocked without tariffs
        h.session.clear()
        await h.click(OWNER_1, f"adm:bd:tog:{bid}")
        assert h.session.calls_of(AnswerCallbackQuery)[-1].show_alert is True
        assert h.store.bundle(bid).enabled is False

        # Set tariffs (invalid rejected, valid accepted)
        await h.click(OWNER_1, f"adm:bd:tar:{bid}")
        await h.send_message(OWNER_1, "invalid")
        assert await h.get_state(OWNER_1) == AdminState.BUNDLE_TARIFFS.state
        await h.send_message(OWNER_1, "30=300, 90=750")
        assert await h.get_state(OWNER_1) is None
        assert h.store.bundle(bid).prices == {30: 300, 90: 750}

        # Now toggle enabled succeeds
        await h.click(OWNER_1, f"adm:bd:tog:{bid}")
        assert h.store.bundle(bid).enabled is True

        # Emoji & button style
        await h.click(OWNER_1, f"adm:bd:e:{bid}")
        await h.send_message(OWNER_1, SAMPLE_EMOJI_ID)
        assert h.store.bundle(bid).icon_emoji_id == SAMPLE_EMOJI_ID
        await h.click(OWNER_1, f"adm:bd:e:{bid}")
        await h.send_message(OWNER_1, "-")
        assert h.store.bundle(bid).icon_emoji_id is None

        await h.click(OWNER_1, f"adm:bd:s:{bid}:success")
        assert h.store.bundle(bid).button_style == "success"
        await h.click(OWNER_1, f"adm:bd:s:{bid}:none")
        assert h.store.bundle(bid).button_style is None

        # Localize 'id' & 'ar'
        for lang in ("id", "ar"):
            await h.click(OWNER_1, f"adm:bdl:{bid}:{lang}")
            t, m = h.last_view(OWNER_1)
            assert_html_balanced(t)
            assert len(m.inline_keyboard[0]) == 4 and len(m.inline_keyboard[1]) == 4

        await h.click(OWNER_1, f"adm:bdt:{bid}:id")
        await h.send_message(OWNER_1, "Paket VIP Lengkap")
        assert h.store.bundle_locale(bid, "id").title == "Paket VIP Lengkap"

        await h.click(OWNER_1, f"adm:bdd:{bid}:id")
        await h.send_message(
            OWNER_1,
            "⭐ Semua channel premium",
            entities=[MessageEntity(type="custom_emoji", offset=0, length=1, custom_emoji_id=SAMPLE_EMOJI_ID)],
        )
        assert f'<tg-emoji emoji-id="{SAMPLE_EMOJI_ID}">⭐</tg-emoji>' in h.store.bundle_locale(bid, "id").description

        # Upload media (wrong text rejected, photo saved) & copy to all 8 langs
        await h.click(OWNER_1, f"adm:bdm:{bid}:id")
        await h.send_message(OWNER_1, "plain text rejected")
        assert await h.get_state(OWNER_1) == AdminState.BUNDLE_MEDIA.state
        await h.send_message(OWNER_1, photo=_make_photo("bd_photo_id"))
        assert await h.get_state(OWNER_1) is None

        await h.click(OWNER_1, f"adm:bdmc:{bid}:id")
        for code in LANGUAGES:
            assert h.store.bundle_locale(bid, code).media_file_id == "bd_photo_id"

        # Autotranslate to 7 other langs
        await h.click(OWNER_1, f"adm:bda:{bid}:id")
        for code in LANGUAGES:
            if code == "id":
                continue
            bloc = h.store.bundle_locale(bid, code)
            assert bloc is not None and bloc.title and bloc.description
            assert f'<tg-emoji emoji-id="{SAMPLE_EMOJI_ID}">⭐</tg-emoji>' in bloc.description
            assert_html_balanced(bloc.description)

        # Live preview
        h.session.clear()
        await h.click(OWNER_1, f"adm:bdp:{bid}:ar")
        photos = h.session.calls_of(SendPhoto)
        assert len(photos) == 1 and photos[0].photo == "bd_photo_id"
        assert_html_balanced(photos[0].caption or "")
        assert f"adm:bdl:{bid}:ar" in all_callbacks(photos[0].reply_markup)

        # Delete bundle confirm & execute
        await h.click(OWNER_1, f"adm:bd:del:{bid}")
        _, del_kb = h.last_view(OWNER_1)
        assert f"adm:bd:delc:{bid}" in all_callbacks(del_kb)
        await h.click(OWNER_1, f"adm:bd:delc:{bid}")
        assert h.store.bundle(bid) is None
    finally:
        await h.close()


# ==============================================================================
# 4. Screen, Button & URL Link Customizer (admin_custom.py)
# ==============================================================================


@_async_test
async def test_screen_link_and_button_customizer(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_google_translate(monkeypatch)
    h = BotHarness()
    try:
        # Open screens list, then 'help' and 'referral' in en, ru, id, ar
        await h.click(OWNER_1, "adm:custom")
        await h.click(OWNER_1, "adm:scr:list")
        for skey in ("help", "referral"):
            for lang in ("en", "ru", "id", "ar"):
                await h.click(OWNER_1, f"adm:scr:{skey}:{lang}")
                text, markup = h.last_view(OWNER_1)
                assert_html_balanced(text)
                assert_callback_lengths(markup)
                assert markup is not None
                assert len(markup.inline_keyboard[0]) == 4
                assert len(markup.inline_keyboard[1]) == 4
                row_codes = [b.text.split()[0] for b in markup.inline_keyboard[0] + markup.inline_keyboard[1]]
                assert row_codes == [LANGUAGE_SHORT[c] for c in LANGUAGES]

        # Edit screen text with premium emoji entity
        await h.click(OWNER_1, "adm:scrt:help:en")
        assert await h.get_state(OWNER_1) == CustomState.SCREEN_TEXT.state
        await h.send_message(
            OWNER_1,
            "⭐ Welcome to FAQ",
            entities=[
                MessageEntity(type="custom_emoji", offset=0, length=1, custom_emoji_id=SAMPLE_EMOJI_ID),
                MessageEntity(type="bold", offset=2, length=7),
            ],
        )
        assert await h.get_state(OWNER_1) is None
        scr_en = h.store.screen("help", "en")
        assert scr_en is not None and scr_en.text is not None
        assert f'<tg-emoji emoji-id="{SAMPLE_EMOJI_ID}">⭐</tg-emoji>' in scr_en.text
        assert "<b>Welcome</b>" in scr_en.text

        # Edit screen media (invalid text rejected, photo saved) + copy to all 8 langs
        await h.click(OWNER_1, "adm:scrm:help:en")
        await h.send_message(OWNER_1, "not a photo")
        assert await h.get_state(OWNER_1) == CustomState.SCREEN_MEDIA.state
        await h.send_message(OWNER_1, photo=_make_photo("help_photo_en"))
        assert await h.get_state(OWNER_1) is None
        assert h.store.screen("help", "en").media_file_id == "help_photo_en"

        await h.click(OWNER_1, "adm:scrmc:help:en")
        for code in LANGUAGES:
            assert h.store.screen("help", code).media_file_id == "help_photo_en"

        # Autotranslate screen to 7 langs + verify Arabic & < > escaping & balanced HTML
        await h.click(OWNER_1, "adm:scra:help:en")
        for code in LANGUAGES:
            if code == "en":
                continue
            sc = h.store.screen("help", code)
            assert sc is not None and sc.text is not None
            assert f'<tg-emoji emoji-id="{SAMPLE_EMOJI_ID}">⭐</tg-emoji>' in sc.text
            assert_html_balanced(sc.text)
        assert "&amp;" in h.store.screen("help", "ar").text

        # Live preview
        h.session.clear()
        await h.click(OWNER_1, "adm:scrp:help:ar")
        photos = h.session.calls_of(SendPhoto)
        assert len(photos) == 1 and photos[0].photo == "help_photo_en"
        assert "adm:scr:help:ar" in all_callbacks(photos[0].reply_markup)

        # Reset screen
        await h.click(OWNER_1, "adm:scrr:help:en")
        assert h.store.screen("help", "en") is None

        # URL Links: leading spaces + premium emoji auto-extracted, invalid URL rejected, valid accepted
        await h.click(OWNER_1, "adm:lnks:home:en")
        await h.click(OWNER_1, "adm:lnka:home:en")
        assert await h.get_state(OWNER_1) == CustomState.LINK_TEXT.state
        # UTF-16 surrogate pair: "  🔥 Support" -> spaces occupy 2 UTF-16 units, 🔥 occupies 2 UTF-16 units
        await h.send_message(
            OWNER_1,
            "  🔥 Support Desk",
            entities=[MessageEntity(type="custom_emoji", offset=2, length=2, custom_emoji_id=SAMPLE_EMOJI_ID)],
        )
        assert await h.get_state(OWNER_1) == CustomState.LINK_URL.state

        await h.send_message(OWNER_1, "ftp://bad.example.com")
        assert await h.get_state(OWNER_1) == CustomState.LINK_URL.state

        await h.send_message(OWNER_1, "https://t.me/support_desk")
        assert await h.get_state(OWNER_1) is None
        en_links = h.store.screen_links("home", "en")
        assert len(en_links) == 1
        assert en_links[0].text == "Support Desk"
        assert en_links[0].emoji_id == SAMPLE_EMOJI_ID
        assert en_links[0].url == "https://t.me/support_desk"

        # Autotranslate URL links to 7 other langs
        await h.click(OWNER_1, "adm:lnka5:home:en")
        for code in LANGUAGES:
            if code == "en":
                continue
            links = h.store.screen_links("home", code)
            assert len(links) == 1
            assert links[0].url == "https://t.me/support_desk"
            assert links[0].emoji_id == SAMPLE_EMOJI_ID

        # Delete URL link
        await h.click(OWNER_1, f"adm:lnkd:{en_links[0].id}:home:en")
        assert h.store.screen_links("home", "en") == []

        # System Buttons
        await h.click(OWNER_1, "adm:btn:list")
        await h.click(OWNER_1, "adm:btn:nav_catalog:en")
        btn_text, btn_kb = h.last_view(OWNER_1)
        assert_html_balanced(btn_text)
        # Row 0 is demo preview button, rows 1 & 2 are 4+4 language buttons
        assert len(btn_kb.inline_keyboard[1]) == 4 and len(btn_kb.inline_keyboard[2]) == 4

        # Edit button text with leading custom emoji -> auto-extracted!
        await h.click(OWNER_1, "adm:btnt:nav_catalog:en")
        await h.send_message(
            OWNER_1,
            "🔥 VIP Store",
            entities=[MessageEntity(type="custom_emoji", offset=0, length=2, custom_emoji_id=SAMPLE_EMOJI_ID)],
        )
        cfg = h.store.button("nav_catalog", "en")
        assert cfg is not None and cfg.text == "VIP Store" and cfg.emoji_id == SAMPLE_EMOJI_ID

        # Edit button emoji directly (invalid rejected, valid accepted)
        await h.click(OWNER_1, "adm:btne:nav_catalog:en")
        await h.send_message(OWNER_1, "nope")
        assert await h.get_state(OWNER_1) == CustomState.BUTTON_EMOJI.state
        await h.send_message(OWNER_1, SAMPLE_EMOJI_ID_2)
        assert await h.get_state(OWNER_1) is None
        assert h.store.button("nav_catalog", "en").emoji_id == SAMPLE_EMOJI_ID_2

        # Clear button emoji
        await h.click(OWNER_1, "adm:btned:nav_catalog:en")
        assert h.store.button("nav_catalog", "en").emoji_id == ""

        # Set button styles
        for style_arg, expected in (("primary", "primary"), ("success", "success"), ("danger", "danger"), ("none", "")):
            await h.click(OWNER_1, f"adm:btns:nav_catalog:en:{style_arg}")
            assert h.store.button("nav_catalog", "en").style == expected

        # Autotranslate button to 7 langs (with style + emoji copied)
        await h.click(OWNER_1, "adm:btns:nav_catalog:en:success")
        await h.click(OWNER_1, "adm:btne:nav_catalog:en")
        await h.send_message(OWNER_1, SAMPLE_EMOJI_ID)
        await h.click(OWNER_1, "adm:btna:nav_catalog:en")
        for code in LANGUAGES:
            if code == "en":
                continue
            bcfg = h.store.button("nav_catalog", code)
            assert bcfg is not None and bcfg.text
            assert bcfg.emoji_id == SAMPLE_EMOJI_ID
            assert bcfg.style == "success"

        # Reset button
        await h.click(OWNER_1, "adm:btnr:nav_catalog:en")
        assert h.store.button("nav_catalog", "en") is None
    finally:
        await h.close()


# ==============================================================================
# 5. Promo wizard & system promo separation
# ==============================================================================


@_async_test
async def test_promo_wizard_and_system_promo_separation() -> None:
    h = BotHarness()
    try:
        cid = -100301
        h.store.add_channel(cid, "Signals Pro")
        bd = h.store.add_bundle("All VIP", [cid])
        h.store.create_promo("REFW123456", "percent", 10, max_uses=1, is_system=True)

        # System promo does NOT crowd list, while counter mentions it
        await h.click(OWNER_1, "adm:prm:list")
        list_text, list_kb = h.last_view(OWNER_1)
        assert "Автоматических реферальных кодов: 1" in list_text
        assert "adm:prm:view:REFW123456" not in all_callbacks(list_kb)

        # Wizard 1: percent (all scope) + validation errors (Cyrillic, non-digit, out-of-range 150)
        await h.click(OWNER_1, "adm:prm:new")
        await h.click(OWNER_1, "adm:prm:kind:percent")
        await h.click(OWNER_1, "adm:prm:sc:all:0")
        assert await h.get_state(OWNER_1) == OpsState.PROMO_CODE.state

        await h.send_message(OWNER_1, "СКИДКА20")
        assert await h.get_state(OWNER_1) == OpsState.PROMO_CODE.state
        assert h.store.promo("СКИДКА20") is None

        await h.send_message(OWNER_1, "VIP20")
        assert await h.get_state(OWNER_1) == OpsState.PROMO_VALUE.state

        await h.send_message(OWNER_1, "twenty")
        assert await h.get_state(OWNER_1) == OpsState.PROMO_VALUE.state
        await h.send_message(OWNER_1, "150")
        assert await h.get_state(OWNER_1) == OpsState.PROMO_VALUE.state

        await h.send_message(OWNER_1, "20")
        assert await h.get_state(OWNER_1) == OpsState.PROMO_LIMIT.state
        await h.send_message(OWNER_1, "abc")
        assert await h.get_state(OWNER_1) == OpsState.PROMO_LIMIT.state
        await h.send_message(OWNER_1, "100")
        assert await h.get_state(OWNER_1) == OpsState.PROMO_EXPIRE.state
        await h.send_message(OWNER_1, "bad")
        assert await h.get_state(OWNER_1) == OpsState.PROMO_EXPIRE.state
        await h.send_message(OWNER_1, "30")
        assert await h.get_state(OWNER_1) is None

        p1 = h.store.promo("VIP20")
        assert p1 is not None and p1.kind == "percent" and p1.value == 20
        assert p1.max_uses == 100 and p1.expires_at is not None
        assert p1.target_type is None and p1.target_id is None

        # Wizard 2: stars (channel scope) + duplicate code rejected
        await h.click(OWNER_1, "adm:prm:new")
        await h.click(OWNER_1, "adm:prm:kind:stars")
        await h.click(OWNER_1, f"adm:prm:sc:channel:{cid}")
        await h.send_message(OWNER_1, "vip20")  # duplicate!
        assert await h.get_state(OWNER_1) == OpsState.PROMO_CODE.state

        await h.send_message(OWNER_1, "STARS50")
        await h.send_message(OWNER_1, "50")
        await h.send_message(OWNER_1, "0")
        await h.send_message(OWNER_1, "0")
        p2 = h.store.promo("STARS50")
        assert p2 is not None and p2.kind == "stars" and p2.value == 50
        assert p2.max_uses is None and p2.expires_at is None
        assert p2.target_type == "channel" and p2.target_id == cid

        # Wizard 3: trial (bundle scope) with auto code generation
        await h.click(OWNER_1, "adm:prm:new")
        await h.click(OWNER_1, "adm:prm:kind:trial")
        await h.click(OWNER_1, f"adm:prm:sc:bundle:{bd.id}")
        await h.send_message(OWNER_1, "auto")
        assert await h.get_state(OWNER_1) == OpsState.PROMO_VALUE.state
        await h.send_message(OWNER_1, "7")
        await h.send_message(OWNER_1, "5")
        await h.send_message(OWNER_1, "14")
        assert await h.get_state(OWNER_1) is None

        manual_promos = h.store.promos(include_system=False)
        auto_promos = [p for p in manual_promos if p.code not in {"VIP20", "STARS50"}]
        assert len(auto_promos) == 1
        p3 = auto_promos[0]
        assert p3.code.startswith("VIP") and p3.kind == "trial" and p3.value == 7
        assert p3.target_type == "bundle" and p3.target_id == bd.id

        # List still hides system promo
        await h.click(OWNER_1, "adm:prm:list")
        ltext, lkb = h.last_view(OWNER_1)
        assert "Промокоды (3)" in ltext
        assert "Автоматических реферальных кодов: 1" in ltext
        cbs = all_callbacks(lkb)
        assert "adm:prm:view:VIP20" in cbs
        assert "adm:prm:view:REFW123456" not in cbs

        # Toggle & delete promo
        await h.click(OWNER_1, "adm:prm:tog:VIP20")
        assert h.store.promo("VIP20").enabled is False
        await h.click(OWNER_1, "adm:prm:tog:VIP20")
        assert h.store.promo("VIP20").enabled is True
        await h.click(OWNER_1, "adm:prm:del:VIP20")
        assert h.store.promo("VIP20") is None
    finally:
        await h.close()


# ==============================================================================
# 6. Subscriber management & Stars refunds
# ==============================================================================


@_async_test
async def test_subscriber_management_grants_revoke_and_refund_rowid_stability() -> None:
    h = BotHarness()
    try:
        c1, c2 = -100401, -100402
        h.store.add_channel(c1, "Alpha")
        h.store.set_channel_locale(c1, "id", title="Saluran Alfa")
        h.store.add_channel(c2, "Beta")
        bd = h.store.add_bundle("VIP Pack", [c1, c2])
        h.store.set_bundle_locale(bd.id, "ar", title="باقة النخبة")

        # Seed 12 users (including Indonesian & Arabic users)
        h.store.record_user(5001, "indo_buyer", "Budi", language_code="id")
        h.store.record_user(5002, "arab_buyer", "Omar", language_code="ar")
        for idx in range(10):
            h.store.record_user(5100 + idx, f"user_{idx}", f"User{idx}", language_code="en")

        # Search: not found username -> found @username -> found numeric ID
        await h.click(OWNER_1, "adm:usr:menu")
        await h.click(OWNER_1, "adm:usr:search")
        assert await h.get_state(OWNER_1) == OpsState.USER_SEARCH.state
        await h.send_message(OWNER_1, "@does_not_exist")
        assert await h.get_state(OWNER_1) == OpsState.USER_SEARCH.state
        assert "не найден" in h.session.calls_of(SendMessage)[-1].text.lower()

        await h.send_message(OWNER_1, "@indo_buyer")
        assert await h.get_state(OWNER_1) is None
        t, _ = h.last_view(OWNER_1)
        assert "5001" in t and "@indo_buyer" in t

        await h.click(OWNER_1, "adm:usr:search")
        await h.send_message(OWNER_1, "5002")
        assert await h.get_state(OWNER_1) is None
        t, _ = h.last_view(OWNER_1)
        assert "5002" in t and "@arab_buyer" in t

        # Paginated lists (all: 12 users -> page 0 has Next, page 1 has Back; act: empty initially)
        await h.click(OWNER_1, "adm:usr:list:all:0")
        _, kb_p0 = h.last_view(OWNER_1)
        assert "adm:usr:list:all:1" in all_callbacks(kb_p0)
        await h.click(OWNER_1, "adm:usr:list:all:1")
        _, kb_p1 = h.last_view(OWNER_1)
        assert "adm:usr:list:all:0" in all_callbacks(kb_p1)

        await h.click(OWNER_1, "adm:usr:list:act:0")
        act_t, _ = h.last_view(OWNER_1)
        assert "Список пуст" in act_t

        # Manual grant for channel -> Indonesian user 5001 gets localized notice in 'id'
        h.session.clear()
        await h.click(OWNER_1, "adm:usr:grant:5001")
        await h.click(OWNER_1, f"adm:usr:gch:5001:{c1}")
        assert await h.get_state(OWNER_1) == OpsState.GRANT_DAYS.state
        await h.send_message(OWNER_1, "not_days")
        assert await h.get_state(OWNER_1) == OpsState.GRANT_DAYS.state
        await h.send_message(OWNER_1, "14")
        assert await h.get_state(OWNER_1) is None
        assert h.store.subscription(5001, c1) is not None

        user_msgs_5001 = [m for m in h.session.calls_of(SendMessage) if int(m.chat_id) == 5001]
        assert len(user_msgs_5001) == 1
        assert "Saluran Alfa" in user_msgs_5001[0].text
        assert "14 hari" in user_msgs_5001[0].text

        # Manual grant for VIP bundle -> Arabic user 5002 gets localized notice in 'ar'
        h.session.clear()
        await h.click(OWNER_1, "adm:usr:grant:5002")
        await h.click(OWNER_1, f"adm:usr:gbd:5002:{bd.id}")
        await h.send_message(OWNER_1, "30")
        assert h.store.subscription(5002, c1) is not None
        assert h.store.subscription(5002, c2) is not None

        user_msgs_5002 = [m for m in h.session.calls_of(SendMessage) if int(m.chat_id) == 5002]
        assert len(user_msgs_5002) == 1
        assert "باقة النخبة" in user_msgs_5002[0].text
        assert "30 يوم" in user_msgs_5002[0].text

        # Active list now includes 5001 and 5002
        await h.click(OWNER_1, "adm:usr:list:act:0")
        _, act_kb = h.last_view(OWNER_1)
        act_cbs = all_callbacks(act_kb)
        assert "adm:usr:view:5001" in act_cbs and "adm:usr:view:5002" in act_cbs

        # Revoke subscription removes sub & kicks member
        h.session.set_member(c1, 5001, "member")
        h.session.clear()
        await h.click(OWNER_1, f"adm:usr:rev:5001:{c1}")
        assert h.store.subscription(5001, c1) is None
        bans = h.session.calls_of(BanChatMember)
        unbans = h.session.calls_of(UnbanChatMember)
        assert len(bans) == 1 and int(bans[0].chat_id) == c1 and bans[0].user_id == 5001
        assert len(unbans) == 1 and int(unbans[0].chat_id) == c1 and unbans[0].user_id == 5001

        # Stars refund: create 2 payments, open reflist, add 3rd newer payment, refund older via captured rowid!
        h.store.activate_subscription(
            user_id=5002, chat_id=c1, days=30, stars=100, telegram_charge_id="chg_old_100", now=1000
        )
        h.store.activate_subscription(
            user_id=5002, chat_id=c1, days=30, stars=200, telegram_charge_id="chg_mid_200", now=2000
        )
        await h.click(OWNER_1, "adm:usr:reflist:5002")
        _, ref_kb = h.last_view(OWNER_1)
        older_btn = next(b for b in all_buttons(ref_kb) if "100 ⭐" in b.text)
        older_cb = older_btn.callback_data
        assert older_cb is not None and older_cb.startswith("adm:usr:rf:5002:")

        # Add a 3rd newer payment BEFORE clicking the older payment's refund button
        h.store.activate_subscription(
            user_id=5002, chat_id=c1, days=30, stars=300, telegram_charge_id="chg_new_300", now=3000
        )

        h.session.clear()
        await h.click(OWNER_1, older_cb)

        # Must refund exact older charge ID
        refunds = h.session.calls_of(RefundStarPayment)
        assert len(refunds) == 1
        assert refunds[0].user_id == 5002
        assert refunds[0].telegram_payment_charge_id == "chg_old_100"

        # DB marked refunded ONLY for chg_old_100
        assert h.store.payment("chg_old_100").refunded_at is not None
        assert h.store.payment("chg_mid_200").refunded_at is None
        assert h.store.payment("chg_new_300").refunded_at is None

        # Arabic user 5002 notified in Arabic
        sent_all = h.session.calls_of(SendMessage)
        buyer_notices = [m for m in sent_all if int(m.chat_id) == 5002]
        assert len(buyer_notices) == 1
        assert "100 ⭐" in buyer_notices[0].text
        assert "استرداد" in buyer_notices[0].text

        # BOTH Owner 1 (1001) and Owner 2 (2002) received audit receipt with initiator ID 1001
        for oid in (OWNER_1, OWNER_2):
            receipts = [m for m in sent_all if int(m.chat_id) == oid and "Возврат выполнен" in m.text]
            assert len(receipts) == 1, f"Owner {oid} missing refund audit receipt"
            assert "chg_old_100" in receipts[0].text
            assert "100 ⭐" in receipts[0].text
            assert f"Инициатор: <code>{OWNER_1}</code>" in receipts[0].text

        # Re-clicking the same refunded rowid does not double-refund
        h.session.clear()
        await h.click(OWNER_1, older_cb)
        assert h.session.calls_of(RefundStarPayment) == []
        assert h.session.calls_of(AnswerCallbackQuery)[-1].show_alert is True
    finally:
        await h.close()


# ==============================================================================
# 7. Segmented Broadcasts
# ==============================================================================


@_async_test
async def test_segmented_broadcasts_delivery_errors_retry_and_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_sleep = asyncio.sleep
    sleep_calls: list[float] = []

    async def _fast_sleep(delay: float) -> None:
        sleep_calls.append(float(delay))
        await real_sleep(0)

    monkeypatch.setattr(admin_ops.asyncio, "sleep", _fast_sleep)

    h = BotHarness()
    try:
        cid = -100501
        h.store.add_channel(cid, "Broadcast VIP")
        now = int(time.time())

        # Active (3): 6001 (id), 6002 (ar -> blocked), 6005 (en -> retry_after)
        # Expired (1): 6003 (en)
        # Non-buyer (1): 6004 (ru)
        h.store.record_user(6001, "u_id", "Indra", language_code="id")
        h.store.record_user(6002, "u_ar", "Tariq", language_code="ar")
        h.store.record_user(6003, "u_exp", "Elena", language_code="en")
        h.store.record_user(6004, "u_non", "Boris", language_code="ru")
        h.store.record_user(6005, "u_retry", "Sam", language_code="en")

        for uid in (6001, 6002, 6005):
            h.store.activate_subscription(
                user_id=uid, chat_id=cid, days=30, stars=100, telegram_charge_id=f"chg_{uid}", now=now
            )
        # User 6003 had a payment in the past and expired subscription
        h.store.activate_subscription(
            user_id=6003, chat_id=cid, days=1, stars=50, telegram_charge_id="chg_6003", now=now - 10 * 86400
        )

        # Verify menu counts for all segments
        await h.click(OWNER_1, "adm:bc:menu")
        _, bc_kb = h.last_view(OWNER_1)
        btn_texts = [b.text for b in all_buttons(bc_kb)]
        assert any("Всем (5)" in t for t in btn_texts)
        assert any("Активным (3)" in t for t in btn_texts)
        assert any("Истёкшие (1)" in t for t in btn_texts)
        assert any("Без покупок (1)" in t for t in btn_texts)

        # Verify lang_pick shows all 8 languages including id & ar
        await h.click(OWNER_1, "adm:bc:seg:lang_pick")
        _, lang_kb = h.last_view(OWNER_1)
        lang_cbs = all_callbacks(lang_kb)
        for code in LANGUAGES:
            assert f"adm:bc:segl:{code}" in lang_cbs
        assert any("Bahasa Indonesia (1)" in b.text for b in all_buttons(lang_kb))
        assert any("العربية (1)" in b.text for b in all_buttons(lang_kb))

        # Verify ch_pick shows our channel with count 3
        await h.click(OWNER_1, "adm:bc:menu")
        await h.click(OWNER_1, "adm:bc:seg:ch_pick")
        _, ch_kb = h.last_view(OWNER_1)
        assert f"adm:bc:segc:{cid}" in all_callbacks(ch_kb)
        assert any("Broadcast VIP (3)" in b.text for b in all_buttons(ch_kb))

        # Select active segment & send HTML text with premium emoji + URL button
        await h.click(OWNER_1, "adm:bc:menu")
        await h.click(OWNER_1, "adm:bc:seg:active")
        assert await h.get_state(OWNER_1) == OpsState.BC_CONTENT.state

        await h.send_message(
            OWNER_1,
            "⭐ Big VIP Promo!",
            entities=[
                MessageEntity(type="custom_emoji", offset=0, length=1, custom_emoji_id=SAMPLE_EMOJI_ID),
                MessageEntity(type="bold", offset=2, length=14),
            ],
        )
        assert await h.get_state(OWNER_1) is None

        # Add URL button: empty/whitespace text rejected, invalid URL rejected, valid accepted
        await h.click(OWNER_1, "adm:bc:addbtn")
        assert await h.get_state(OWNER_1) == OpsState.BC_BTN_TEXT.state
        await h.send_message(OWNER_1, "   ")
        assert await h.get_state(OWNER_1) == OpsState.BC_BTN_TEXT.state
        assert "не может быть пустым" in h.session.calls_of(SendMessage)[-1].text

        await h.send_message(
            OWNER_1,
            "🔥 Claim Now",
            entities=[MessageEntity(type="custom_emoji", offset=0, length=2, custom_emoji_id=SAMPLE_EMOJI_ID)],
        )
        assert await h.get_state(OWNER_1) == OpsState.BC_BTN_URL.state
        await h.send_message(OWNER_1, "not_a_url")
        assert await h.get_state(OWNER_1) == OpsState.BC_BTN_URL.state
        await h.send_message(OWNER_1, "https://example.com/vip")
        assert await h.get_state(OWNER_1) is None

        # Inject TelegramForbiddenError for 6002 and one-time TelegramRetryAfter for 6005
        retry_hits = {"6005": 0}

        def _delivery_hook(method: TelegramMethod[Any]) -> Exception | None:
            if isinstance(method, SendMessage):
                target = int(method.chat_id)
                if target == 6002:
                    return TelegramForbiddenError(method=method, message="Forbidden: bot was blocked by the user")
                if target == 6005 and retry_hits["6005"] == 0:
                    retry_hits["6005"] += 1
                    return TelegramRetryAfter(method=method, message="Too Many Requests", retry_after=1)
            return None

        h.session.error_hook = _delivery_hook
        h.session.clear()

        await h.click(OWNER_1, "adm:bc:go")

        # Wait for the background broadcast task to finish
        for _ in range(100):
            recent = h.store.recent_broadcasts(5)
            if recent and recent[0]["finished_at"] is not None:
                break
            await real_sleep(0.01)

        recent = h.store.recent_broadcasts(5)
        assert len(recent) == 1
        bc = recent[0]
        assert bc["finished_at"] is not None
        assert bc["segment"] == "active"
        assert bc["total"] == 3 and bc["sent"] == 2 and bc["failed"] == 1

        # Verify SendMessage calls targeted ONLY active segment (6001, 6002, 6005), never 6003 or 6004
        delivery_calls = [c for c in h.session.calls_of(SendMessage) if int(c.chat_id) != OWNER_1]
        delivery_targets = [int(c.chat_id) for c in delivery_calls]
        assert 6001 in delivery_targets
        assert 6002 in delivery_targets
        assert delivery_targets.count(6005) == 2  # initial TelegramRetryAfter + successful retry
        assert 6003 not in delivery_targets and 6004 not in delivery_targets

        # Verify HTML text & URL button delivered
        c_6001 = next(c for c in delivery_calls if int(c.chat_id) == 6001)
        assert f'<tg-emoji emoji-id="{SAMPLE_EMOJI_ID}">⭐</tg-emoji>' in c_6001.text
        assert "<b>Big VIP Promo!</b>" in c_6001.text
        btn_6001 = all_buttons(c_6001.reply_markup)[0]
        assert btn_6001.text == "Claim Now" and btn_6001.url == "https://example.com/vip"

        # Verify retry backoff (retry_after=1 -> 1.5s) and blocked user flag updated
        assert any(abs(d - 1.5) < 1e-6 for d in sleep_calls)
        assert h.store.user(6002).is_blocked is True
        assert h.store.user(6001).is_blocked is False
        assert h.store.user(6005).is_blocked is False

        # Verify history view renders the completed broadcast
        h.session.error_hook = None
        await h.click(OWNER_1, "adm:bc:hist")
        hist_text, _ = h.last_view(OWNER_1)
        assert "2/3" in hist_text and "active" in hist_text

        # Also verify photo-only broadcast (without caption) delivers SendPhoto cleanly
        await h.click(OWNER_1, "adm:bc:menu")
        await h.click(OWNER_1, "adm:bc:seg:lang_pick")
        await h.click(OWNER_1, "adm:bc:segl:id")
        await h.send_message(OWNER_1, photo=_make_photo("bc_photo_only"))
        h.session.clear()
        await h.click(OWNER_1, "adm:bc:go")
        for _ in range(100):
            rec2 = h.store.recent_broadcasts(5)
            if len(rec2) >= 2 and rec2[0]["finished_at"] is not None:
                break
            await real_sleep(0.01)
        sent_photos = [c for c in h.session.calls_of(SendPhoto) if int(c.chat_id) == 6001]
        assert len(sent_photos) == 1 and sent_photos[0].photo == "bc_photo_only"
    finally:
        await h.close()


@_async_test
async def test_segmented_broadcast_photo_with_html_caption_and_url_button(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reproduces photo + HTML caption + URL button broadcast (catches bot/rich.py:74 html_caption bug)."""
    real_sleep = asyncio.sleep

    async def _fast_sleep(_delay: float) -> None:
        await real_sleep(0)

    monkeypatch.setattr(admin_ops.asyncio, "sleep", _fast_sleep)

    h = BotHarness()
    try:
        cid = -100502
        h.store.add_channel(cid, "Photo Broadcast VIP")
        h.store.record_user(6101, "photo_sub", "Dina", language_code="id")
        h.store.activate_subscription(
            user_id=6101, chat_id=cid, days=30, stars=100, telegram_charge_id="chg_6101"
        )

        await h.click(OWNER_1, "adm:bc:menu")
        await h.click(OWNER_1, "adm:bc:seg:active")
        assert await h.get_state(OWNER_1) == OpsState.BC_CONTENT.state

        await h.send_message(
            OWNER_1,
            photo=_make_photo("bc_banner_caption"),
            caption="⭐ Big Photo Promo!",
            caption_entities=[
                MessageEntity(type="custom_emoji", offset=0, length=1, custom_emoji_id=SAMPLE_EMOJI_ID),
                MessageEntity(type="bold", offset=2, length=16),
            ],
        )
        assert await h.get_state(OWNER_1) is None

        await h.click(OWNER_1, "adm:bc:addbtn")
        await h.send_message(OWNER_1, "Open Offer")
        await h.send_message(OWNER_1, "https://example.com/photo-offer")

        h.session.clear()
        await h.click(OWNER_1, "adm:bc:go")
        for _ in range(100):
            recent = h.store.recent_broadcasts(5)
            if recent and recent[0]["finished_at"] is not None:
                break
            await real_sleep(0.01)

        sent_photos = [c for c in h.session.calls_of(SendPhoto) if int(c.chat_id) == 6101]
        assert len(sent_photos) == 1
        assert sent_photos[0].photo == "bc_banner_caption"
        assert f'<tg-emoji emoji-id="{SAMPLE_EMOJI_ID}">⭐</tg-emoji>' in (sent_photos[0].caption or "")
        assert "<b>Big Photo Promo!</b>" in (sent_photos[0].caption or "")
        assert all_buttons(sent_photos[0].reply_markup)[0].url == "https://example.com/photo-offer"
    finally:
        await h.close()


# ==============================================================================
# 8. Analytics, CSV, Settings & Malformed Callback Fuzzing
# ==============================================================================


@_async_test
async def test_analytics_all_tabs_periods_and_csv_exports() -> None:
    h = BotHarness()
    try:
        cid = -100601
        now = int(time.time())
        h.store.add_channel(cid, "Analytics VIP")
        h.store.update_channel(cid, prices={30: 150}, enabled=True)
        bd = h.store.add_bundle("Bundle Stats", [cid])
        h.store.update_bundle(bd.id, prices={30: 250}, enabled=True)

        # Users across languages including id, ar, and formula-injection strings
        h.store.record_user(7001, "+formula_user", "=CMD|' /C calc'!A0", language_code="id", utm_source="@evil_utm")
        h.store.record_user(7002, "arab_u", "Layla", language_code="ar", referrer_id=7001)
        h.store.record_user(7003, "en_u", "Alice", language_code="en", utm_source="yt")
        h.store.create_promo("STAT10", "percent", 10)
        h.store.activate_subscription(
            user_id=7001,
            chat_id=cid,
            days=30,
            stars=135,
            telegram_charge_id="chg_s1",
            now=now,
            promo_code="STAT10",
            discount_stars=15,
        )
        h.store.redeem_promo("STAT10", 7001)
        h.store.activate_bundle_subscription(
            user_id=7002, bundle_id=bd.id, days=30, stars=250, telegram_charge_id="chg_s2", now=now
        )
        h.store.mark_referral_rewarded(7002, 7, "days")
        for ev in ("start", "catalog", "view_channel", "checkout", "paid", "joined"):
            h.store.log_event(7001, ev, target_id=cid, now=now)

        # Entry point
        await h.click(OWNER_1, "adm:stats")
        t, kb = h.last_view(OWNER_1)
        assert "Обзор статистики" in t
        assert_html_balanced(t)
        assert_callback_lengths(kb)

        # Every stats tab × every period
        for tab in ("ov", "fn", "pr", "lg", "ut", "pm", "rc"):
            for period in PERIODS:
                await h.click(OWNER_1, f"adm:st:{tab}:{period}")
                tab_text, tab_kb = h.last_view(OWNER_1)
                assert tab_text.strip()
                assert_html_balanced(tab_text)
                assert_callback_lengths(tab_kb)
                if tab == "lg":
                    assert "Bahasa Indonesia" in tab_text
                    assert "العربية" in tab_text

        # CSV exports: payments & users (UTF-8 BOM + formula neutralization)
        h.session.clear()
        await h.click(OWNER_1, "adm:stcsv:pay")
        await h.click(OWNER_1, "adm:stcsv:usr")
        docs = h.session.calls_of(SendDocument)
        assert len(docs) == 2

        pay_doc = docs[0].document
        assert isinstance(pay_doc, BufferedInputFile) and pay_doc.filename == "payments.csv"
        assert pay_doc.data.startswith(b"\xef\xbb\xbf")
        pay_rows = list(csv.reader(io.StringIO(pay_doc.data.decode("utf-8-sig"))))
        assert len(pay_rows) == 3  # header + 2 payments
        row_7001 = next(r for r in pay_rows[1:] if r[2] == "7001")
        assert row_7001[3] == "'+formula_user"
        assert row_7001[11] == "'@evil_utm"

        usr_doc = docs[1].document
        assert isinstance(usr_doc, BufferedInputFile) and usr_doc.filename == "users.csv"
        assert usr_doc.data.startswith(b"\xef\xbb\xbf")
        usr_rows = list(csv.reader(io.StringIO(usr_doc.data.decode("utf-8-sig"))))
        assert len(usr_rows) == 4  # header + 3 users
        u_7001 = next(r for r in usr_rows[1:] if r[0] == "7001")
        assert u_7001[1] == "'+formula_user"
        assert u_7001[2] == "'=CMD|' /C calc'!A0"
        assert u_7001[5] == "'@evil_utm"
    finally:
        await h.close()


@_async_test
async def test_settings_toggles_langs_rate_cmds_testemoji_and_referrals() -> None:
    h = BotHarness()
    try:
        # Open settings & verify 4+4 language buttons
        await h.click(OWNER_1, "adm:cfg:menu")
        text, kb = h.last_view(OWNER_1)
        assert_html_balanced(text)
        assert kb is not None
        # Rows 0,1 = alert toggles; rows 2,3 = 4+4 default language buttons
        assert len(kb.inline_keyboard[2]) == 4
        assert len(kb.inline_keyboard[3]) == 4
        dlang_cbs = [b.callback_data for b in kb.inline_keyboard[2] + kb.inline_keyboard[3]]
        assert dlang_cbs == [f"adm:cfg:dlang:{c}" for c in LANGUAGES]

        # notify_new_user first tap flips OFF (False) -> ON (True) immediately!
        assert h.store.get_bool_setting("notify_new_user", False) is False
        await h.click(OWNER_1, "adm:cfg:tog:notify_new_user")
        assert h.store.get_bool_setting("notify_new_user", False) is True
        await h.click(OWNER_1, "adm:cfg:tog:notify_new_user")
        assert h.store.get_bool_setting("notify_new_user", False) is False

        # Change default_lang: id -> ar -> en
        for target_lang in ("id", "ar", "en"):
            await h.click(OWNER_1, f"adm:cfg:dlang:{target_lang}")
            assert h.store.default_lang() == target_lang

        # Update stars_usd_rate: invalid rejected, valid accepted
        await h.click(OWNER_1, "adm:cfg:rate")
        assert await h.get_state(OWNER_1) == OpsState.CFG_RATE.state
        for bad_rate in ("notnum", "0", "-0.5", "100"):
            await h.send_message(OWNER_1, bad_rate)
            assert await h.get_state(OWNER_1) == OpsState.CFG_RATE.state
        await h.send_message(OWNER_1, "0,0215")
        assert await h.get_state(OWNER_1) is None
        assert abs(h.store.get_float_setting("stars_usd_rate") - 0.0215) < 1e-6

        # Sync commands for all 8 languages + default (9 SetMyCommands calls)
        h.session.clear()
        await h.click(OWNER_1, "adm:cfg:cmds")
        cmd_calls = h.session.calls_of(SetMyCommands)
        assert len(cmd_calls) == len(LANGUAGES) + 1
        lang_codes = [c.language_code for c in cmd_calls]
        for code in LANGUAGES:
            assert code in lang_codes
        assert None in lang_codes

        # Premium emoji self-test: success path
        h.session.clear()
        await h.click(OWNER_1, "adm:cfg:testemoji")
        sent = h.session.calls_of(SendMessage)
        assert len(sent) == 1
        assert "пройден!" in sent[0].text
        assert "<tg-emoji" in sent[0].text

        # Premium emoji self-test: TelegramBadRequest fallback path
        def _reject_emoji(method: TelegramMethod[Any]) -> Exception | None:
            if isinstance(method, SendMessage) and "<tg-emoji" in method.text:
                return TelegramBadRequest(method=method, message="Bad Request: DOCUMENT_INVALID")
            return None

        h.session.error_hook = _reject_emoji
        h.session.clear()
        await h.click(OWNER_1, "adm:cfg:testemoji")
        h.session.error_hook = None
        sent_fb = h.session.calls_of(SendMessage)
        assert len(sent_fb) == 2
        assert "Telegram отклонил прем-эмодзи" in sent_fb[1].text
        assert "DOCUMENT_INVALID" in sent_fb[1].text

        # Referral settings quick E2E verification
        h.store.add_channel(-100777, "Ref Target")
        await h.click(OWNER_1, "adm:ref:menu")
        await h.click(OWNER_1, "adm:ref:tog")
        assert h.store.get_bool_setting("ref_enabled") is False
        await h.click(OWNER_1, "adm:ref:tog")
        assert h.store.get_bool_setting("ref_enabled") is True
        await h.click(OWNER_1, "adm:ref:days")
        await h.send_message(OWNER_1, "10")
        assert h.store.get_int_setting("ref_reward_days") == 10
        await h.click(OWNER_1, "adm:ref:disc")
        await h.send_message(OWNER_1, "95")  # >90 rejected
        assert await h.get_state(OWNER_1) == OpsState.REF_DISCOUNT.state
        await h.send_message(OWNER_1, "15")
        assert h.store.get_int_setting("ref_discount_percent") == 15
        await h.click(OWNER_1, "adm:ref:ch")
        await h.click(OWNER_1, "adm:ref:setch:-100777")
        assert h.store.get_int_setting("ref_target_channel_id") == -100777
    finally:
        await h.close()


@_async_test
async def test_malformed_admin_callbacks_never_raise() -> None:
    h = BotHarness()
    try:
        malformed_callbacks = [
            "adm:st:bad:bad",
            "adm:st:ov:bad",
            "adm:st:onlythree",
            "adm:channel:abc",
            "adm:toggle:abc",
            "adm:chdel:abc",
            "adm:chdelc:abc",
            "adm:tariffs:abc",
            "adm:che:abc",
            "adm:chm:abc:en",
            "adm:chm:1:xx",
            "adm:usr:view:xyz",
            "adm:usr:list:all:bad",
            "adm:usr:grant:xyz",
            "adm:usr:gch:1:bad",
            "adm:usr:rev:1:bad",
            "adm:usr:reflist:bad",
            "adm:usr:rf:1:bad",
            "adm:scr:fake:en",
            "adm:scr:home:xx",
            "adm:scrt:fake:en",
            "adm:scrm:fake:en",
            "adm:btn:fake:en",
            "adm:btn:nav_catalog:xx",
            "adm:btne:fake:en",
            "adm:chs:1:evil",
            "adm:chs:abc:primary",
            "adm:bd:s:1:evil",
            "adm:bd:s:abc:primary",
            "adm:bdd:abc:en",
            "adm:bdm:abc:en",
            "adm:lnkd:bad:home:en",
            "adm:prm:sc:bad:0",
            "adm:prm:sc:channel:bad",
            "adm:ref:setch:bad",
            "adm:cfg:tog:evil_key",
            "adm:cfg:dlang:xx",
        ]
        for cb in malformed_callbacks:
            await h.click(OWNER_1, cb)
    finally:
        await h.close()


@_async_test
async def test_admin_cards_show_deep_links_cache_get_me_and_roundtrip_to_checkout() -> None:
    h = BotHarness()
    try:
        cid = -1005556667778
        h.session.register_channel(cid, "Secret Photos")
        h.store.add_channel(cid, "Secret Photos")
        h.store.update_channel(cid, description="Full archive", prices={30: 199}, enabled=True)
        bd = h.store.add_bundle("All VIP")
        h.store.toggle_bundle_channel(bd.id, cid)
        h.store.update_bundle(bd.id, prices={30: 299}, enabled=True)

        # Transient get_me failure must degrade cleanly without poisoning the username cache
        fail_once = {"fail": True}

        def _transient_get_me(method: Any) -> Exception | None:
            if isinstance(method, GetMe) and fail_once["fail"]:
                fail_once["fail"] = False
                return RuntimeError("transient network error")
            return None

        h.session.error_hook = _transient_get_me
        await h.click(OWNER_1, f"adm:channel:{cid}")
        degraded_text, degraded_markup = h.last_view(OWNER_1)
        assert "Secret Photos" in degraded_text
        assert "Ссылка:" not in degraded_text
        assert not any(b.copy_text is not None for b in all_buttons(degraded_markup))

        # Next card render recovers, fetches get_me once, and caches it for subsequent views
        h.session.error_hook = None
        h.session.clear()
        await h.click(OWNER_1, f"adm:channel:{cid}")
        ch_text, ch_markup = h.last_view(OWNER_1)
        assert_html_balanced(ch_text)
        expected_ch_link = f"https://t.me/{BOT_USERNAME}?start=ch_{cid}"
        assert f"<code>{expected_ch_link}</code>" in ch_text
        ch_copy = [b for b in all_buttons(ch_markup) if b.copy_text is not None]
        assert len(ch_copy) == 1
        assert ch_copy[0].copy_text.text == expected_ch_link

        await h.click(OWNER_1, f"adm:bd:v:{bd.id}")
        bd_text, bd_markup = h.last_view(OWNER_1)
        assert_html_balanced(bd_text)
        expected_bd_link = f"https://t.me/{BOT_USERNAME}?start=bd_{bd.id}"
        assert f"<code>{expected_bd_link}</code>" in bd_text
        bd_copy = [b for b in all_buttons(bd_markup) if b.copy_text is not None]
        assert len(bd_copy) == 1
        assert bd_copy[0].copy_text.text == expected_bd_link

        # get_me was called only once across both cards thanks to caching
        assert len(h.session.calls_of(GetMe)) == 1

        # Round-trip: customer opening the copied channel & bundle deep links lands straight on purchase cards
        ch_payload = ch_copy[0].copy_text.text.split("?start=", 1)[1]
        h.session.clear()
        await h.send_message(NON_OWNER, f"/start {ch_payload}")
        user_ch_text, user_ch_markup = h.last_view(NON_OWNER)
        assert "Secret Photos" in user_ch_text
        assert f"buy:ch:{cid}:30" in all_callbacks(user_ch_markup)

        bd_payload = bd_copy[0].copy_text.text.split("?start=", 1)[1]
        h.session.clear()
        await h.send_message(NON_OWNER, f"/start {bd_payload}")
        user_bd_text, user_bd_markup = h.last_view(NON_OWNER)
        assert "All VIP" in user_bd_text
        assert f"buy:bd:{bd.id}:30" in all_callbacks(user_bd_markup)
    finally:
        await h.close()
