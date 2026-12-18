"""Owner-only administration panel styled with TgAndroidIcons."""
from __future__ import annotations

import html
import re
from contextlib import suppress
from typing import Any

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import BaseFilter, Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from . import icons as ic
from .access import Access, inspect_channel
from .admin_custom import build_custom_admin_router
from .admin_ops import build_ops_admin_router
from .automation import Automation
from .i18n import DEFAULT_LANG, LANGUAGE_NAMES, LANGUAGE_SHORT, LANGUAGES
from .owners import OwnerSpec, normalize_owner_ids
from .rich import (
    STYLE_LABELS,
    extract_first_custom_emoji_id,
    extract_html,
    extract_media,
    make_button,
    render_screen_message,
)
from .store import Bundle, Channel, Store
from .translator import translate_to_all
from .ui import build_bundle_view, build_channel_view

try:
    from .ui import MENU_TEXTS
except ImportError:  # pragma: no cover
    MENU_TEXTS: frozenset[str] = frozenset()


class AdminState(StatesGroup):
    """Inputs collected by the owner panel."""

    ADD_CHANNEL = State()
    TITLE = State()
    DESCRIPTION = State()
    TARIFFS = State()
    BANNER = State()
    CHANNEL_MEDIA = State()
    CHANNEL_EMOJI = State()
    BUNDLE_ADD = State()
    BUNDLE_TITLE = State()
    BUNDLE_DESC = State()
    BUNDLE_MEDIA = State()
    BUNDLE_TARIFFS = State()
    BUNDLE_EMOJI = State()


_INTEGER = re.compile(r"^-?\d+$")
_TARIFF = re.compile(r"^\s*(\d+)\s*=\s*(\d+)\s*$")


class _AdminTextFilter(BaseFilter):
    async def __call__(self, message: Message) -> bool:
        text = message.text
        return bool(text and not text.startswith("/") and text not in MENU_TEXTS)


class _AdminNumericFilter(BaseFilter):
    async def __call__(self, message: Message) -> bool:
        text = (message.text or "").strip()
        return bool(text and _INTEGER.fullmatch(text))


class _OwnerPrivateFilter(BaseFilter):
    def __init__(self, owner_ids: OwnerSpec) -> None:
        self.owner_ids = normalize_owner_ids(owner_ids)

    async def __call__(self, message: Message) -> bool:
        return _is_owner_private(message, self.owner_ids)


def _is_owner_private(message: Message, owner_ids: OwnerSpec) -> bool:
    owners = owner_ids if isinstance(owner_ids, frozenset) else normalize_owner_ids(owner_ids)
    return bool(
        message.from_user
        and message.from_user.id in owners
        and message.chat
        and message.chat.type == "private"
    )


def _is_owner_callback(query: CallbackQuery, owner_ids: OwnerSpec) -> bool:
    owners = owner_ids if isinstance(owner_ids, frozenset) else normalize_owner_ids(owner_ids)
    message = query.message
    return bool(
        query.from_user
        and query.from_user.id in owners
        and message
        and message.chat
        and message.chat.type == "private"
    )


def _cancel_markup(back_cb: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[make_button("Отмена", icon=ic.CLOSE_CIRCLE, callback_data=back_cb, style="danger")]]
    )


def _panel_keyboard(store: Store) -> InlineKeyboardMarkup:
    rows = [
        [
            make_button("Каналы", icon=ic.CHANNEL, callback_data="adm:list", style="primary"),
            make_button("VIP-пакеты", icon=ic.VIP, callback_data="adm:bd:list", style="primary"),
        ],
        [
            make_button("Добавить канал", icon=ic.CHANNEL_ADD, callback_data="adm:add", style="success"),
            make_button("Кастомизация", icon=ic.PALETTE, callback_data="adm:custom"),
        ],
        [
            make_button("Статистика", icon=ic.BAR_CHART, callback_data="adm:stats", style="primary"),
            make_button("Подписчики", icon=ic.USERS, callback_data="adm:usr:menu"),
        ],
        [
            make_button("Промокоды", icon=ic.TAG, callback_data="adm:prm:list"),
            make_button("Рефералы", icon=ic.USER_PLUS, callback_data="adm:ref:menu"),
        ],
        [
            make_button("Рассылка", icon=ic.SEND, callback_data="adm:bc:menu"),
            make_button("Настройки", icon=ic.SETTINGS, callback_data="adm:cfg:menu"),
        ],
        [
            make_button("Авто-дожимы", icon=ic.TREND_CIRCLE, callback_data="adm:ndg:menu"),
            make_button("Бэкап БД", icon=ic.DOWNLOAD, callback_data="adm:bkp:menu"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _panel_text(store: Store) -> str:
    channels = store.channels(include_hidden=True)
    shown = sum(1 for c in channels if c.enabled)
    bundles = store.bundles(include_hidden=True)
    shown_b = sum(1 for b in bundles if b.enabled)
    summary = store.stats()
    return (
        f"{ic.CROWN} <b>Панель владельца</b>\n\n"
        f"<blockquote>"
        f"{ic.CHANNEL} Каналов: {len(channels)} (в продаже: {shown})\n"
        f"{ic.VIP} VIP-пакетов: {len(bundles)} (в продаже: {shown_b})\n"
        f"{ic.KEY} Активных подписчиков: <b>{summary['active']}</b>\n"
        f"{ic.STAR} Выручка всего: <b>{summary['stars']} ⭐</b> ({summary['payments']} опл.)"
        f"</blockquote>\n\n"
        "Выберите раздел:"
    )


def _clean_bot_username(bot_username: str | None) -> str:
    if not isinstance(bot_username, str):
        return ""
    cleaned = bot_username.strip().lstrip("@")
    if not cleaned or not re.fullmatch(r"[A-Za-z0-9_]{3,64}", cleaned):
        return ""
    return cleaned


def channel_deep_link(bot_username: str | None, chat_id: int) -> str:
    uname = _clean_bot_username(bot_username)
    if not uname:
        return ""
    return f"https://t.me/{uname}?start=ch_{chat_id}"


def bundle_deep_link(bot_username: str | None, bundle_id: int) -> str:
    uname = _clean_bot_username(bot_username)
    if not uname:
        return ""
    return f"https://t.me/{uname}?start=bd_{bundle_id}"


def _channel_text(
    channel: Channel, store: Store | None = None, *, notice: str = "", bot_username: str = ""
) -> str:
    tariffs = ", ".join(
        f"{days} дн. — {stars} ⭐" for days, stars in sorted(channel.prices.items())
    ) or "не настроены"
    status = "🟢 продаётся" if channel.enabled else "⚪ скрыт"
    description = channel.description or "(нет описания)"
    emoji_line = f"\nИконка: <code>{channel.icon_emoji_id}</code>" if channel.icon_emoji_id else ""
    style_line = f"\nЦвет кнопки: <b>{STYLE_LABELS.get(channel.button_style, 'Стандартный')}</b>"
    langs_line = ""
    if store is not None:
        locs = store.channel_locales(channel.chat_id)
        filled = [
            LANGUAGE_SHORT[c]
            for c in LANGUAGES
            if c in locs and (locs[c].title or locs[c].description or locs[c].media_file_id)
        ]
        langs_line = f"\nЯзыки: <b>{', '.join(filled) if filled else 'базовый'}</b>"
    link = channel_deep_link(bot_username, channel.chat_id)
    link_line = f"\nСсылка: <code>{html.escape(link)}</code>" if link else ""
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""
    return (
        f"{header_notice}"
        f"{ic.CHANNEL} <b>{html.escape(channel.title)}</b>\n\n"
        f"<blockquote>"
        f"ID: <code>{channel.chat_id}</code>\n"
        f"Статус: {status}\n"
        f"Тарифы: {tariffs}"
        f"{emoji_line}{style_line}{langs_line}{link_line}"
        f"</blockquote>\n\n"
        f"<b>Описание:</b>\n{description}"
    )


def _channel_keyboard(
    channel: Channel, default_lang: str = DEFAULT_LANG, *, bot_username: str = ""
) -> InlineKeyboardMarkup:
    cid = channel.chat_id
    rows = [
        [
            make_button(
                f"Тексты и медиа ({len(LANGUAGES)} языков)",
                icon=ic.GLOBE,
                callback_data=f"adm:chloc:{cid}:{default_lang}",
                style="primary",
            )
        ],
    ]
    link = channel_deep_link(bot_username, cid)
    if link:
        rows.append([make_button("Скопировать ссылку", icon=ic.COPY, copy_text=link)])
    rows.extend(
        [
            [
                make_button("Тарифы", icon=ic.CARD, callback_data=f"adm:tariffs:{cid}"),
                make_button("Прем-эмодзи", icon=ic.STAR_SPARKLE, callback_data=f"adm:che:{cid}"),
            ],
            [
                make_button("Обыч.", callback_data=f"adm:chs:{cid}:none"),
                make_button("Синий", callback_data=f"adm:chs:{cid}:primary", style="primary"),
                make_button("Зелён.", callback_data=f"adm:chs:{cid}:success", style="success"),
                make_button("Красн.", callback_data=f"adm:chs:{cid}:danger", style="danger"),
            ],
            [
                make_button(
                    "Скрыть" if channel.enabled else "Показать",
                    icon=ic.EYE_OFF if channel.enabled else ic.EYE,
                    callback_data=f"adm:toggle:{cid}",
                    style="success" if not channel.enabled else None,
                ),
                make_button("Удалить", icon=ic.TRASH, callback_data=f"adm:chdel:{cid}", style="danger"),
            ],
            [make_button("К каналам", icon=ic.BACK, callback_data="adm:list")],
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _channel_locale_view(
    store: Store, channel: Channel, lang: str, *, notice: str = ""
) -> tuple[str, InlineKeyboardMarkup]:
    cid = channel.chat_id
    loc = store.channel_locale(cid, lang)
    all_locs = store.channel_locales(cid)
    eff_title = (loc.title if loc and loc.title else None) or channel.title
    eff_desc = (loc.description if loc and loc.description else None) or channel.description or "(нет описания)"
    media_str = f"{loc.media_type} (активно)" if (loc and loc.media_type and loc.media_file_id) else "нет"
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""

    text = (
        f"{header_notice}"
        f"{ic.GLOBE} <b>Канал · {html.escape(channel.title)}</b>\n"
        f"<blockquote>"
        f"Язык: <b>{LANGUAGE_NAMES[lang]}</b>\n"
        f"Название: <b>{html.escape(eff_title)}</b>\n"
        f"Обложка: <b>{media_str}</b>"
        f"</blockquote>\n\n"
        f"<b>Описание:</b>\n{eff_desc}"
    )

    rows: list[list[InlineKeyboardButton]] = []
    r1: list[InlineKeyboardButton] = []
    r2: list[InlineKeyboardButton] = []
    half = (len(LANGUAGES) + 1) // 2
    for idx, code in enumerate(LANGUAGES):
        c = all_locs.get(code)
        dot = " ·" if (c and (c.title or c.description or c.media_file_id)) else ""
        btn = make_button(
            f"{LANGUAGE_SHORT[code]}{dot}",
            icon=ic.CHECK if code == lang else None,
            callback_data=f"adm:chloc:{cid}:{code}",
            style="primary" if code == lang else None,
        )
        (r1 if idx < half else r2).append(btn)
    rows.extend([r1, r2])
    rows.append(
        [
            make_button("Название", icon=ic.EDIT, callback_data=f"adm:cht:{cid}:{lang}"),
            make_button("Описание", icon=ic.EDIT, callback_data=f"adm:chd:{cid}:{lang}"),
        ]
    )
    rows.append(
        [
            make_button("Обложка", icon=ic.PHOTO, callback_data=f"adm:chm:{cid}:{lang}"),
            make_button("Превью", icon=ic.EYE, callback_data=f"adm:chp:{cid}:{lang}", style="primary"),
        ]
    )
    if loc and loc.media_file_id:
        rows.append(
            [
                make_button(f"Обложку на {len(LANGUAGES)} яз.", icon=ic.CLIP, callback_data=f"adm:chmc:{cid}:{lang}"),
                make_button("Убрать обложку", icon=ic.TRASH, callback_data=f"adm:chmd:{cid}:{lang}", style="danger"),
            ]
        )
    rows.append(
        [
            make_button(
                f"Автоперевод на др. {len(LANGUAGES) - 1} яз.",
                icon=ic.GLOBE,
                callback_data=f"adm:cha:{cid}:{lang}",
                style="success",
            )
        ]
    )
    rows.append([make_button("К каналу", icon=ic.BACK, callback_data=f"adm:channel:{cid}")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def _channels_keyboard(channels: list[Channel]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for channel in channels:
        status_txt = "" if channel.enabled else " (скрыт)"
        rows.append(
            [
                make_button(
                    f"{channel.title}{status_txt}",
                    icon=channel.icon_emoji_id or (ic.CHANNEL if channel.enabled else ic.EYE_OFF),
                    callback_data=f"adm:channel:{channel.chat_id}",
                    style=channel.button_style,
                )
            ]
        )
    rows.append([make_button("Добавить канал", icon=ic.CHANNEL_ADD, callback_data="adm:add", style="success")])
    rows.append([make_button("В панель", icon=ic.BACK, callback_data="adm:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _bundle_text(bundle: Bundle, store: Store, *, notice: str = "", bot_username: str = "") -> str:
    tariffs = ", ".join(
        f"{days} дн. — {stars} ⭐" for days, stars in sorted(bundle.prices.items())
    ) or "не настроены"
    status = "🟢 продаётся" if bundle.enabled else "⚪ скрыт"
    ch_names: list[str] = []
    for cid in bundle.channel_ids:
        ch = store.channel(cid)
        ch_names.append(html.escape(ch.title) if ch else str(cid))
    channels_str = ", ".join(ch_names) or "не выбраны"
    link = bundle_deep_link(bot_username, bundle.id)
    link_line = f"\nСсылка: <code>{html.escape(link)}</code>" if link else ""
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""
    return (
        f"{header_notice}"
        f"{ic.VIP} <b>VIP-пакет · {html.escape(bundle.title)}</b> (#{bundle.id})\n\n"
        f"<blockquote>"
        f"Статус: {status}\n"
        f"Каналы ({len(bundle.channel_ids)}): {channels_str}\n"
        f"Тарифы: {tariffs}\n"
        f"Цвет кнопки: <b>{STYLE_LABELS.get(bundle.button_style, 'Стандартный')}</b>"
        f"{link_line}"
        f"</blockquote>\n\n"
        f"<b>Описание:</b>\n{bundle.description or '(нет)'}"
    )


def _bundle_keyboard(
    bundle: Bundle, default_lang: str = DEFAULT_LANG, *, bot_username: str = ""
) -> InlineKeyboardMarkup:
    bid = bundle.id
    rows = [
        [
            make_button(
                f"Тексты и медиа ({len(LANGUAGES)} языков)",
                icon=ic.GLOBE,
                callback_data=f"adm:bdl:{bid}:{default_lang}",
                style="primary",
            )
        ],
    ]
    link = bundle_deep_link(bot_username, bid)
    if link:
        rows.append([make_button("Скопировать ссылку", icon=ic.COPY, copy_text=link)])
    rows.extend(
        [
            [
                make_button(f"Каналы ({len(bundle.channel_ids)})", icon=ic.CHANNEL, callback_data=f"adm:bd:ch:{bid}"),
                make_button("Тарифы", icon=ic.CARD, callback_data=f"adm:bd:tar:{bid}"),
            ],
            [make_button("Прем-эмодзи кнопки", icon=ic.STAR_SPARKLE, callback_data=f"adm:bd:e:{bid}")],
            [
                make_button("Обыч.", callback_data=f"adm:bd:s:{bid}:none"),
                make_button("Синий", callback_data=f"adm:bd:s:{bid}:primary", style="primary"),
                make_button("Зелён.", callback_data=f"adm:bd:s:{bid}:success", style="success"),
                make_button("Красн.", callback_data=f"adm:bd:s:{bid}:danger", style="danger"),
            ],
            [
                make_button(
                    "Скрыть" if bundle.enabled else "Показать",
                    icon=ic.EYE_OFF if bundle.enabled else ic.EYE,
                    callback_data=f"adm:bd:tog:{bid}",
                    style="success" if not bundle.enabled else None,
                ),
                make_button("Удалить", icon=ic.TRASH, callback_data=f"adm:bd:del:{bid}", style="danger"),
            ],
            [make_button("К VIP-пакетам", icon=ic.BACK, callback_data="adm:bd:list")],
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _bundle_locale_view(
    store: Store, bundle: Bundle, lang: str, *, notice: str = ""
) -> tuple[str, InlineKeyboardMarkup]:
    bid = bundle.id
    loc = store.bundle_locale(bid, lang)
    all_locs = store.bundle_locales(bid)
    eff_title = (loc.title if loc and loc.title else None) or bundle.title
    eff_desc = (loc.description if loc and loc.description else None) or bundle.description or "(нет описания)"
    media_str = f"{loc.media_type} (активно)" if (loc and loc.media_type and loc.media_file_id) else "нет"
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""

    text = (
        f"{header_notice}"
        f"{ic.GLOBE} <b>VIP-пакет · {html.escape(bundle.title)}</b>\n"
        f"<blockquote>"
        f"Язык: <b>{LANGUAGE_NAMES[lang]}</b>\n"
        f"Название: <b>{html.escape(eff_title)}</b>\n"
        f"Обложка: <b>{media_str}</b>"
        f"</blockquote>\n\n"
        f"<b>Описание:</b>\n{eff_desc}"
    )
    rows: list[list[InlineKeyboardButton]] = []
    r1: list[InlineKeyboardButton] = []
    r2: list[InlineKeyboardButton] = []
    half = (len(LANGUAGES) + 1) // 2
    for idx, code in enumerate(LANGUAGES):
        c = all_locs.get(code)
        dot = " ·" if (c and (c.title or c.description or c.media_file_id)) else ""
        btn = make_button(
            f"{LANGUAGE_SHORT[code]}{dot}",
            icon=ic.CHECK if code == lang else None,
            callback_data=f"adm:bdl:{bid}:{code}",
            style="primary" if code == lang else None,
        )
        (r1 if idx < half else r2).append(btn)
    rows.extend([r1, r2])
    rows.append(
        [
            make_button("Название", icon=ic.EDIT, callback_data=f"adm:bdt:{bid}:{lang}"),
            make_button("Описание", icon=ic.EDIT, callback_data=f"adm:bdd:{bid}:{lang}"),
        ]
    )
    rows.append(
        [
            make_button("Обложка", icon=ic.PHOTO, callback_data=f"adm:bdm:{bid}:{lang}"),
            make_button("Превью", icon=ic.EYE, callback_data=f"adm:bdp:{bid}:{lang}", style="primary"),
        ]
    )
    if loc and loc.media_file_id:
        rows.append(
            [
                make_button(f"Обложку на {len(LANGUAGES)} яз.", icon=ic.CLIP, callback_data=f"adm:bdmc:{bid}:{lang}"),
                make_button("Убрать обложку", icon=ic.TRASH, callback_data=f"adm:bdmd:{bid}:{lang}", style="danger"),
            ]
        )
    rows.append(
        [
            make_button(
                f"Автоперевод на др. {len(LANGUAGES) - 1} яз.",
                icon=ic.GLOBE,
                callback_data=f"adm:bda:{bid}:{lang}",
                style="success",
            )
        ]
    )
    rows.append([make_button("К пакету", icon=ic.BACK, callback_data=f"adm:bd:v:{bid}")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


async def _show_panel(target: Message | CallbackQuery, store: Store) -> None:
    await render_screen_message(target, _panel_text(store), reply_markup=_panel_keyboard(store))


async def _safe_answer(query: CallbackQuery, text: str = "", *, alert: bool = False) -> None:
    with suppress(TelegramAPIError):
        await query.answer(text, show_alert=alert)


def _extract_forwarded_channel(message: Message) -> tuple[int, str] | None:
    origin = getattr(message, "forward_origin", None)
    chat = getattr(origin, "chat", None)
    if chat and getattr(chat, "type", None) == "channel":
        return int(chat.id), str(getattr(chat, "title", "") or "")
    legacy = getattr(message, "forward_from_chat", None)
    if legacy and getattr(legacy, "type", None) == "channel":
        return int(legacy.id), str(getattr(legacy, "title", "") or "")
    sender = getattr(message, "sender_chat", None)
    if sender and getattr(sender, "type", None) == "channel":
        return int(sender.id), str(getattr(sender, "title", "") or "")
    return None


def _parse_chat_id(message: Message) -> int | None:
    value = (message.text or "").strip()
    if _INTEGER.fullmatch(value):
        return int(value)
    return None


def _parse_tariffs(value: str) -> dict[int, int]:
    """Parse ``days=stars`` pairs and enforce Telegram Stars limits."""
    if not value.strip():
        raise ValueError("Укажите хотя бы один тариф, например: 7=50, 30=150")
    result: dict[int, int] = {}
    for item in value.split(","):
        match = _TARIFF.fullmatch(item)
        if not match:
            raise ValueError("Формат тарифа: дни=звёзды, например 7=50, 30=150")
        days, stars = map(int, match.groups())
        if not 1 <= days <= 3650:
            raise ValueError("Срок должен быть от 1 до 3650 дней")
        if not 1 <= stars <= 10_000:
            raise ValueError("Цена должна быть от 1 до 10000 ⭐")
        if days in result:
            raise ValueError("Срок не должен повторяться")
        result[days] = stars
    if len(result) > 12:
        raise ValueError("Можно добавить не больше 12 тарифов")
    return result


def build_admin_router(
    owner_id: OwnerSpec,
    store: Store,
    access: Access | None = None,
    automation: Automation | None = None,
) -> Router:
    """Build the complete owner-only router (channels, bundles, customizer, ops)."""
    router = Router(name="admin")
    owners = normalize_owner_ids(owner_id)

    router.include_router(build_custom_admin_router(owners, store))
    router.include_router(build_ops_admin_router(owners, store, access, automation))

    owner_filter = _OwnerPrivateFilter(owners)

    @router.message(Command("admin"), owner_filter)
    async def admin_command(message: Message, state: FSMContext) -> None:
        await state.clear()
        await _show_panel(message, store)

    @router.callback_query(F.data == "adm:menu")
    async def admin_menu(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners):
            return
        await state.clear()
        await _safe_answer(query)
        await _show_panel(query, store)

    @router.message(Command("cancel"), StateFilter("*"), owner_filter)
    async def cancel(message: Message, state: FSMContext) -> None:
        await state.clear()
        await _show_panel(message, store)

    bot_username_cache: dict[str, str] = {}

    async def _bot_username(bot: Any) -> str:
        if "name" not in bot_username_cache and bot is not None:
            with suppress(Exception):
                me = await bot.get_me()
                uname = _clean_bot_username(getattr(me, "username", None))
                if uname:
                    bot_username_cache["name"] = uname
        return bot_username_cache.get("name", "")

    def _ch_kb(ch: Channel, *, bot_username: str = "") -> InlineKeyboardMarkup:
        return _channel_keyboard(ch, store.default_lang(), bot_username=bot_username)

    def _bd_kb(bd: Bundle, *, bot_username: str = "") -> InlineKeyboardMarkup:
        return _bundle_keyboard(bd, store.default_lang(), bot_username=bot_username)

    def _target_bot(target: Message | CallbackQuery) -> Any:
        if target.bot is not None:
            return target.bot
        if isinstance(target, CallbackQuery) and isinstance(target.message, Message):
            return target.message.bot
        return None

    async def _render_channel_card(
        target: Message | CallbackQuery, ch: Channel, *, notice: str = ""
    ) -> None:
        uname = await _bot_username(_target_bot(target))
        await render_screen_message(
            target,
            _channel_text(ch, store, notice=notice, bot_username=uname),
            reply_markup=_ch_kb(ch, bot_username=uname),
        )

    async def _render_bundle_card(
        target: Message | CallbackQuery, bd: Bundle, *, notice: str = ""
    ) -> None:
        uname = await _bot_username(_target_bot(target))
        await render_screen_message(
            target,
            _bundle_text(bd, store, notice=notice, bot_username=uname),
            reply_markup=_bd_kb(bd, bot_username=uname),
        )

    # ------------------------------------------------------------------
    # Channels CRUD & 8-language Localization
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "adm:add")
    async def add_channel_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners):
            return
        await _safe_answer(query)
        await state.set_state(AdminState.ADD_CHANNEL)
        await render_screen_message(
            query,
            f"{ic.CHANNEL_ADD} <b>Добавление канала</b>\n\n"
            "Пришлите пересланный пост из приватного канала или его числовой ID (например, <code>-100...</code>).\n\n"
            "<blockquote>Бот должен быть администратором канала с правом приглашать и блокировать участников.</blockquote>",
            reply_markup=_cancel_markup("adm:list"),
        )

    @router.callback_query(F.data == "adm:list")
    async def channel_list(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners):
            return
        await state.clear()
        await _safe_answer(query)
        channels = store.channels(include_hidden=True)
        text = (
            f"{ic.CHANNEL} <b>Каналы ({len(channels)})</b>"
            if channels
            else f"{ic.CHANNEL} <b>Каналы</b>\n\n<blockquote>Каналы ещё не добавлены.</blockquote>"
        )
        await render_screen_message(query, text, reply_markup=_channels_keyboard(channels))

    @router.callback_query(F.data.startswith("adm:channel:"))
    async def channel_details(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        await state.clear()
        await _safe_answer(query)
        try:
            channel_id = int(query.data.split(":", 2)[2])
        except (ValueError, IndexError):
            return
        channel = store.channel(channel_id)
        if not channel:
            await render_screen_message(query, "Канал не найден.", reply_markup=_panel_keyboard(store))
            return
        await _render_channel_card(query, channel)

    @router.callback_query(F.data.startswith("adm:toggle:"))
    async def toggle_channel(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            channel_id = int(query.data.split(":", 2)[2])
        except (ValueError, IndexError):
            return
        channel = store.channel(channel_id)
        if not channel:
            await _safe_answer(query, "Канал не найден", alert=True)
            return
        if not channel.enabled and not channel.prices:
            await _safe_answer(query, "Сначала добавьте хотя бы один тариф", alert=True)
            return
        store.update_channel(channel_id, enabled=not channel.enabled)
        await _safe_answer(query, "Статус обновлён")
        updated = store.channel(channel_id)
        if updated:
            await _render_channel_card(query, updated)

    @router.callback_query(F.data.startswith("adm:chdel:"))
    async def channel_delete_confirm(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            cid = int(query.data.split(":", 2)[2])
        except (ValueError, IndexError):
            return
        ch = store.channel(cid)
        if not ch:
            await _safe_answer(query, "Канал не найден", alert=True)
            return
        await _safe_answer(query)
        rows = [
            [make_button("Да, удалить канал", icon=ic.TRASH, callback_data=f"adm:chdelc:{cid}", style="danger")],
            [make_button("Отмена", icon=ic.BACK, callback_data=f"adm:channel:{cid}")],
        ]
        await render_screen_message(
            query,
            f"{ic.WARN} Удалить канал <b>{html.escape(ch.title)}</b> и все его активные подписки из базы?",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data.startswith("adm:chdelc:"))
    async def channel_delete_exec(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            cid = int(query.data.split(":", 2)[2])
        except (ValueError, IndexError):
            return
        store.delete_channel(cid)
        await _safe_answer(query, "Канал удалён")
        channels = store.channels(include_hidden=True)
        await render_screen_message(query, f"{ic.CHANNEL} <b>Каналы ({len(channels)})</b>", reply_markup=_channels_keyboard(channels))

    @router.callback_query(F.data.startswith("adm:tariffs:"))
    async def tariffs_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            cid = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        await _safe_answer(query)
        await state.update_data(channel_id=cid)
        await state.set_state(AdminState.TARIFFS)
        await render_screen_message(
            query,
            f"{ic.CARD} Отправьте тарифы в формате <code>7=50, 30=150, 90=400</code> (дни=⭐).",
            reply_markup=_cancel_markup(f"adm:channel:{cid}"),
        )

    @router.callback_query(F.data.startswith("adm:che:"))
    async def channel_emoji_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            cid = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        await _safe_answer(query)
        await state.set_state(AdminState.CHANNEL_EMOJI)
        await state.update_data(channel_id=cid)
        await render_screen_message(
            query,
            f"{ic.STAR_SPARKLE} Отправьте <b>премиум-эмодзи</b> (или его ID) для кнопки канала в каталоге, или <code>-</code> чтобы вернуть стандартный.",
            reply_markup=_cancel_markup(f"adm:channel:{cid}"),
        )

    @router.message(AdminState.CHANNEL_EMOJI, owner_filter, _AdminTextFilter())
    async def channel_emoji_save(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        cid = int(data["channel_id"])
        raw = (message.text or "").strip()
        try:
            if raw == "-":
                store.update_channel(cid, icon_emoji_id=None)
            else:
                eid = extract_first_custom_emoji_id(message)
                if not eid:
                    await message.answer(
                        "Отправьте премиум-эмодзи, его числовой ID или «-».",
                        reply_markup=_cancel_markup(f"adm:channel:{cid}"),
                    )
                    return
                store.update_channel(cid, icon_emoji_id=eid)
        except ValueError as exc:
            await state.clear()
            await message.answer(str(exc), reply_markup=_panel_keyboard(store))
            return
        await state.clear()
        ch = store.channel(cid)
        if ch:
            await _render_channel_card(message, ch, notice="Эмодзи кнопки обновлён")

    @router.callback_query(F.data.startswith("adm:chs:"))
    async def channel_style_set(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_cid, style_val = query.data.split(":", 3)
            cid = int(raw_cid)
        except ValueError:
            return
        if style_val not in {"none", "primary", "success", "danger"}:
            return
        try:
            store.update_channel(cid, button_style=None if style_val == "none" else style_val)
        except ValueError as exc:
            await _safe_answer(query, str(exc), alert=True)
            return
        await _safe_answer(query, "Цвет обновлён")
        ch = store.channel(cid)
        if ch:
            await _render_channel_card(query, ch)

    # Localized channel editor + Live Preview
    @router.callback_query(F.data.startswith("adm:chloc:"))
    async def channel_loc_open(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_cid, lang = query.data.split(":", 3)
            ch = store.channel(int(raw_cid))
        except ValueError:
            return
        if not ch or lang not in LANGUAGES:
            return
        await state.clear()
        await _safe_answer(query)
        text, markup = _channel_locale_view(store, ch, lang)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:chp:"))
    async def channel_loc_preview(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_cid, lang = query.data.split(":", 3)
            ch = store.channel(int(raw_cid))
        except ValueError:
            return
        if not ch or lang not in LANGUAGES:
            return
        await _safe_answer(query)
        view = build_channel_view(store, ch, lang)
        rows = list(view.markup.inline_keyboard[:-1]) if view.markup else []
        rows.append([make_button("Закрыть превью", icon=ic.BACK, callback_data=f"adm:chloc:{ch.chat_id}:{lang}")])
        await render_screen_message(
            query,
            view.text,
            media_type=view.media_type,
            media_file_id=view.media_file_id,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data.startswith("adm:cht:") | F.data.startswith("adm:title:"))
    async def channel_title_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        parts = query.data.split(":")
        try:
            cid = int(parts[2])
        except (ValueError, IndexError):
            return
        lang = parts[3] if len(parts) > 3 else None
        if lang is not None and lang not in LANGUAGES:
            return
        await _safe_answer(query)
        await state.update_data(channel_id=cid, lang=lang)
        await state.set_state(AdminState.TITLE)
        back = f"adm:chloc:{cid}:{lang}" if lang else f"adm:channel:{cid}"
        lbl = f" ({LANGUAGE_NAMES[lang]})" if lang else ""
        await render_screen_message(
            query, f"{ic.EDIT} Отправьте новое название канала{lbl}.", reply_markup=_cancel_markup(back)
        )

    @router.callback_query(F.data.startswith("adm:chd:") | F.data.startswith("adm:desc:"))
    async def channel_desc_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        parts = query.data.split(":")
        try:
            cid = int(parts[2])
        except (ValueError, IndexError):
            return
        lang = parts[3] if len(parts) > 3 else None
        if lang is not None and lang not in LANGUAGES:
            return
        await _safe_answer(query)
        await state.update_data(channel_id=cid, lang=lang)
        await state.set_state(AdminState.DESCRIPTION)
        back = f"adm:chloc:{cid}:{lang}" if lang else f"adm:channel:{cid}"
        lbl = f" ({LANGUAGE_NAMES[lang]})" if lang else ""
        await render_screen_message(
            query,
            f"{ic.EDIT} Отправьте описание канала{lbl}.\nПоддерживаются HTML и <b>премиум-эмодзи</b>.",
            reply_markup=_cancel_markup(back),
        )

    @router.callback_query(F.data.startswith("adm:chm:"))
    async def channel_media_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_cid, lang = query.data.split(":", 3)
            cid = int(raw_cid)
        except ValueError:
            return
        if lang not in LANGUAGES:
            return
        await _safe_answer(query)
        await state.update_data(channel_id=cid, lang=lang)
        await state.set_state(AdminState.CHANNEL_MEDIA)
        await render_screen_message(
            query,
            f"{ic.PHOTO} Пришлите <b>фото, видео или GIF</b> для обложки канала ({LANGUAGE_NAMES[lang]}).",
            reply_markup=_cancel_markup(f"adm:chloc:{cid}:{lang}"),
        )

    @router.message(AdminState.CHANNEL_MEDIA, owner_filter, F.photo | F.video | F.animation)
    async def channel_media_save(message: Message, state: FSMContext) -> None:
        media = extract_media(message)
        if not media:
            return
        data = await state.get_data()
        cid, lang = int(data["channel_id"]), data["lang"]
        store.set_channel_locale(cid, lang, media_type=media[0], media_file_id=media[1])
        await state.clear()
        ch = store.channel(cid)
        if ch:
            text, markup = _channel_locale_view(store, ch, lang, notice="Обложка сохранена")
            await render_screen_message(message, text, reply_markup=markup)

    @router.message(AdminState.CHANNEL_MEDIA, owner_filter)
    async def channel_media_wrong(message: Message, state: FSMContext) -> None:
        if message.text and message.text.startswith("/"):
            return
        data = await state.get_data()
        await message.answer(
            "Пришлите фото, видео или GIF.",
            reply_markup=_cancel_markup(f"adm:chloc:{data['channel_id']}:{data['lang']}"),
        )

    @router.callback_query(F.data.startswith("adm:chmc:"))
    async def channel_media_copy(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_cid, lang = query.data.split(":", 3)
            cid = int(raw_cid)
        except ValueError:
            return
        if lang not in LANGUAGES:
            return
        ok = store.copy_channel_media_to_all(cid, lang)
        await _safe_answer(
            query,
            f"Обложка применена ко всем {len(LANGUAGES)} языкам!" if ok else "Сначала загрузите обложку",
            alert=not ok,
        )
        ch = store.channel(cid)
        if ch:
            text, markup = _channel_locale_view(
                store, ch, lang, notice=f"Обложка применена ко всем {len(LANGUAGES)} языкам" if ok else ""
            )
            await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:chmd:"))
    async def channel_media_del(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_cid, lang = query.data.split(":", 3)
            cid = int(raw_cid)
        except ValueError:
            return
        if lang not in LANGUAGES:
            return
        store.set_channel_locale(cid, lang, media_type=None, media_file_id=None)
        await _safe_answer(query, "Обложка удалена")
        ch = store.channel(cid)
        if ch:
            text, markup = _channel_locale_view(store, ch, lang, notice="Обложка удалена")
            await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:cha:"))
    async def channel_autotranslate(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_cid, lang = query.data.split(":", 3)
            cid = int(raw_cid)
        except ValueError:
            return
        ch = store.channel(cid)
        if not ch or lang not in LANGUAGES:
            return
        loc = store.channel_locale(cid, lang)
        src_title = (loc.title if loc and loc.title else None) or ch.title
        src_desc = (loc.description if loc and loc.description else None) or ch.description
        await _safe_answer(query, f"Перевожу канал на {len(LANGUAGES) - 1} языков…")
        titles, failed_t = await translate_to_all(src_title, lang, is_html=False, context="title")
        descs, failed_d = (
            await translate_to_all(src_desc, lang, is_html=True, context="description") if src_desc else ({}, [])
        )
        save_failed: list[str] = []
        for tlang in LANGUAGES:
            if tlang == lang:
                continue
            kw: dict[str, Any] = {}
            if tlang in titles:
                kw["title"] = titles[tlang].strip()[:80]
            if tlang in descs:
                kw["description"] = descs[tlang]
            if kw:
                try:
                    store.set_channel_locale(cid, tlang, **kw)
                except ValueError:
                    save_failed.append(tlang)
        failed = sorted(set(failed_t) | set(failed_d) | set(save_failed))
        note = "Переведено на остальные языки" + (f" (ошибки: {', '.join(failed)})" if failed else "")
        text, markup = _channel_locale_view(store, ch, lang, notice=note)
        await render_screen_message(query, text, reply_markup=markup)

    async def add_from_message(message: Message, state: FSMContext) -> None:
        if not _is_owner_private(message, owners):
            return
        forwarded = _extract_forwarded_channel(message)
        channel_id = forwarded[0] if forwarded else _parse_chat_id(message)
        suggested_title = forwarded[1] if forwarded else ""
        if channel_id is None:
            await message.answer(
                "Нужен пересланный пост из канала или числовой ID, например -1001234567890.",
                reply_markup=_cancel_markup("adm:list"),
            )
            return
        try:
            inspected_title = await inspect_channel(message.bot, channel_id)
            store.add_channel(channel_id, inspected_title or suggested_title or str(channel_id))
        except ValueError as exc:
            await message.answer(str(exc), reply_markup=_cancel_markup("adm:list"))
            return
        await state.clear()
        channel = store.channel(channel_id)
        if channel:
            await _render_channel_card(
                message, channel, notice="Канал добавлен! Настройте тарифы и включите показ."
            )

    @router.message(AdminState.ADD_CHANNEL, owner_filter, F.forward_origin)
    async def add_forwarded_channel(message: Message, state: FSMContext) -> None:
        await add_from_message(message, state)

    @router.message(AdminState.ADD_CHANNEL, owner_filter, _AdminNumericFilter())
    async def add_numeric_channel(message: Message, state: FSMContext) -> None:
        await add_from_message(message, state)

    @router.message(AdminState.ADD_CHANNEL, owner_filter)
    async def add_channel_invalid(message: Message, state: FSMContext) -> None:
        if message.text and message.text.startswith("/"):
            return
        await add_from_message(message, state)

    @router.message(AdminState.TITLE, owner_filter, _AdminTextFilter())
    async def title_value(message: Message, state: FSMContext) -> None:
        if not message.text:
            return
        data = await state.get_data()
        cid = int(data["channel_id"])
        lang = data.get("lang")
        title = message.text.strip()
        try:
            if lang:
                store.set_channel_locale(cid, lang, title=title)
                if lang == store.default_lang():
                    store.update_channel(cid, title=title)
            else:
                store.update_channel(cid, title=title)
        except ValueError as exc:
            await message.answer(str(exc))
            return
        await state.clear()
        ch = store.channel(cid)
        if ch and lang:
            text, markup = _channel_locale_view(store, ch, lang, notice="Название сохранено")
            await render_screen_message(message, text, reply_markup=markup)
        elif ch:
            await _render_channel_card(message, ch, notice="Название сохранено")

    @router.message(AdminState.DESCRIPTION, owner_filter, _AdminTextFilter())
    async def description_value(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        cid = int(data["channel_id"])
        lang = data.get("lang")
        rich_desc = extract_html(message)
        try:
            if lang:
                store.set_channel_locale(cid, lang, description=rich_desc)
                if lang == store.default_lang():
                    store.update_channel(cid, description=rich_desc)
            else:
                store.update_channel(cid, description=rich_desc)
        except ValueError as exc:
            await message.answer(str(exc))
            return
        await state.clear()
        ch = store.channel(cid)
        if ch and lang:
            text, markup = _channel_locale_view(store, ch, lang, notice="Описание сохранено")
            await render_screen_message(message, text, reply_markup=markup)
        elif ch:
            await _render_channel_card(message, ch, notice="Описание сохранено")

    @router.message(AdminState.TARIFFS, owner_filter, _AdminTextFilter())
    async def tariffs_value(message: Message, state: FSMContext) -> None:
        if not message.text:
            return
        data = await state.get_data()
        cid = int(data["channel_id"])
        try:
            tariffs = _parse_tariffs(message.text)
        except ValueError as exc:
            await message.answer(str(exc), reply_markup=_cancel_markup(f"adm:channel:{cid}"))
            return
        try:
            store.update_channel(cid, prices=tariffs)
        except ValueError as exc:
            await state.clear()
            await message.answer(str(exc), reply_markup=_panel_keyboard(store))
            return
        await state.clear()
        ch = store.channel(cid)
        if ch:
            await _render_channel_card(message, ch, notice="Тарифы сохранены")

    @router.callback_query(F.data == "adm:banner")
    async def banner_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners):
            return
        await _safe_answer(query)
        await state.set_state(AdminState.BANNER)
        await render_screen_message(
            query,
            f"{ic.PHOTO} Пришлите фото для баннера каталога (применится ко всем {len(LANGUAGES)} языкам). Удалить: /remove_banner",
            reply_markup=_cancel_markup("adm:menu"),
        )

    @router.message(AdminState.BANNER, owner_filter, F.photo)
    async def banner_photo(message: Message, state: FSMContext) -> None:
        if not message.photo:
            return
        store.set_banner(message.photo[-1].file_id)
        await state.clear()
        await _show_panel(message, store)

    @router.message(AdminState.BANNER, owner_filter, Command("remove_banner"))
    async def banner_remove(message: Message, state: FSMContext) -> None:
        store.set_banner(None)
        await state.clear()
        await _show_panel(message, store)

    # ------------------------------------------------------------------
    # VIP Bundles Management
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "adm:bd:list")
    async def bundles_list(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners):
            return
        await state.clear()
        await _safe_answer(query)
        bundles = store.bundles(include_hidden=True)
        rows = [
            [
                make_button(
                    f"{b.title} ({len(b.channel_ids)} кан.){'' if b.enabled else ' · скрыт'}",
                    icon=b.icon_emoji_id or (ic.VIP if b.enabled else ic.EYE_OFF),
                    callback_data=f"adm:bd:v:{b.id}",
                    style=b.button_style,
                )
            ]
            for b in bundles
        ]
        rows.append([make_button("Создать VIP-пакет", icon=ic.PLUS_CIRCLE, callback_data="adm:bd:add", style="success")])
        rows.append([make_button("В панель", icon=ic.BACK, callback_data="adm:menu")])
        await render_screen_message(
            query,
            f"{ic.VIP} <b>VIP-пакеты (бандлы)</b>\n\n"
            "<blockquote>Одна подписка — мгновенный доступ сразу к нескольким закрытым каналам.</blockquote>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data == "adm:bd:add")
    async def bundle_add_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners):
            return
        await _safe_answer(query)
        await state.set_state(AdminState.BUNDLE_ADD)
        await render_screen_message(
            query,
            f"{ic.VIP} Введите название нового VIP-пакета (например, <code>VIP All Access</code>).",
            reply_markup=_cancel_markup("adm:bd:list"),
        )

    @router.message(AdminState.BUNDLE_ADD, owner_filter, _AdminTextFilter())
    async def bundle_add_save(message: Message, state: FSMContext) -> None:
        if not message.text:
            return
        try:
            bd = store.add_bundle(message.text.strip())
        except ValueError as exc:
            await message.answer(str(exc), reply_markup=_cancel_markup("adm:bd:list"))
            return
        await state.clear()
        await _render_bundle_card(message, bd, notice="VIP-пакет создан")

    @router.callback_query(F.data.startswith("adm:bd:v:"))
    async def bundle_view(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        await state.clear()
        try:
            bid = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        bd = store.bundle(bid)
        if not bd:
            await _safe_answer(query, "Пакет не найден", alert=True)
            return
        await _safe_answer(query)
        await _render_bundle_card(query, bd)

    async def _show_bundle_channels_pick(query: CallbackQuery, bid: int) -> None:
        bd = store.bundle(bid)
        if not bd:
            return
        all_ch = store.channels(include_hidden=True)
        rows = []
        for ch in all_ch:
            inc = ch.chat_id in bd.channel_ids
            rows.append(
                [
                    make_button(
                        ch.title,
                        icon=ic.OK_CIRCLE if inc else ic.CHANNEL,
                        callback_data=f"adm:bd:tch:{bid}:{ch.chat_id}",
                        style="success" if inc else None,
                    )
                ]
            )
        rows.append([make_button("К пакету", icon=ic.BACK, callback_data=f"adm:bd:v:{bid}")])
        await render_screen_message(
            query,
            f"{ic.CHANNEL} <b>Каналы пакета «{html.escape(bd.title)}»:</b>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data.startswith("adm:bd:ch:"))
    async def bundle_channels_pick(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            bid = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        await _safe_answer(query)
        await _show_bundle_channels_pick(query, bid)

    @router.callback_query(F.data.startswith("adm:bd:tch:"))
    async def bundle_toggle_ch(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, _, raw_bid, raw_cid = query.data.split(":", 4)
            bid, cid = int(raw_bid), int(raw_cid)
        except ValueError:
            return
        store.toggle_bundle_channel(bid, cid)
        await _safe_answer(query)
        await _show_bundle_channels_pick(query, bid)

    @router.callback_query(F.data.startswith("adm:bd:tar:"))
    async def bundle_tariffs_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            bid = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        await _safe_answer(query)
        await state.update_data(bundle_id=bid)
        await state.set_state(AdminState.BUNDLE_TARIFFS)
        await render_screen_message(
            query,
            f"{ic.CARD} Отправьте тарифы VIP-пакета в формате <code>30=300, 90=750</code>.",
            reply_markup=_cancel_markup(f"adm:bd:v:{bid}"),
        )

    @router.message(AdminState.BUNDLE_TARIFFS, owner_filter, _AdminTextFilter())
    async def bundle_tariffs_save(message: Message, state: FSMContext) -> None:
        if not message.text:
            return
        bid = int((await state.get_data())["bundle_id"])
        try:
            tariffs = _parse_tariffs(message.text)
        except ValueError as exc:
            await message.answer(str(exc), reply_markup=_cancel_markup(f"adm:bd:v:{bid}"))
            return
        try:
            store.update_bundle(bid, prices=tariffs)
        except ValueError as exc:
            await state.clear()
            await message.answer(str(exc), reply_markup=_panel_keyboard(store))
            return
        await state.clear()
        bd = store.bundle(bid)
        if bd:
            await _render_bundle_card(message, bd, notice="Тарифы сохранены")

    @router.callback_query(F.data.startswith("adm:bd:tog:"))
    async def bundle_toggle(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            bid = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        bd = store.bundle(bid)
        if not bd:
            return
        if not bd.enabled and (not bd.prices or not bd.channel_ids):
            await _safe_answer(query, "Сначала выберите каналы и настройте тарифы", alert=True)
            return
        store.update_bundle(bid, enabled=not bd.enabled)
        await _safe_answer(query, "Статус обновлён")
        updated = store.bundle(bid)
        if updated:
            await _render_bundle_card(query, updated)

    @router.callback_query(F.data.startswith("adm:bd:e:"))
    async def bundle_emoji_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            bid = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        await _safe_answer(query)
        await state.set_state(AdminState.BUNDLE_EMOJI)
        await state.update_data(bundle_id=bid)
        await render_screen_message(
            query,
            f"{ic.STAR_SPARKLE} Отправьте премиум-эмодзи (или ID) для кнопки VIP-пакета, или <code>-</code> для стандартного.",
            reply_markup=_cancel_markup(f"adm:bd:v:{bid}"),
        )

    @router.message(AdminState.BUNDLE_EMOJI, owner_filter, _AdminTextFilter())
    async def bundle_emoji_save(message: Message, state: FSMContext) -> None:
        bid = int((await state.get_data())["bundle_id"])
        raw = (message.text or "").strip()
        try:
            if raw == "-":
                store.update_bundle(bid, icon_emoji_id=None)
            else:
                eid = extract_first_custom_emoji_id(message)
                if not eid:
                    await message.answer(
                        "Отправьте премиум-эмодзи, числовой ID или «-».",
                        reply_markup=_cancel_markup(f"adm:bd:v:{bid}"),
                    )
                    return
                store.update_bundle(bid, icon_emoji_id=eid)
        except ValueError as exc:
            await state.clear()
            await message.answer(str(exc), reply_markup=_panel_keyboard(store))
            return
        await state.clear()
        bd = store.bundle(bid)
        if bd:
            await _render_bundle_card(message, bd, notice="Эмодзи кнопки обновлён")

    @router.callback_query(F.data.startswith("adm:bd:s:"))
    async def bundle_style_set(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, _, raw_bid, style_val = query.data.split(":", 4)
            bid = int(raw_bid)
        except ValueError:
            return
        if style_val not in {"none", "primary", "success", "danger"}:
            return
        try:
            store.update_bundle(bid, button_style=None if style_val == "none" else style_val)
        except ValueError as exc:
            await _safe_answer(query, str(exc), alert=True)
            return
        await _safe_answer(query, "Цвет обновлён")
        bd = store.bundle(bid)
        if bd:
            await _render_bundle_card(query, bd)

    @router.callback_query(F.data.startswith("adm:bd:del:"))
    async def bundle_del_confirm(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            bid = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        bd = store.bundle(bid)
        if not bd:
            return
        await _safe_answer(query)
        rows = [
            [make_button("Да, удалить VIP-пакет", icon=ic.TRASH, callback_data=f"adm:bd:delc:{bid}", style="danger")],
            [make_button("Отмена", icon=ic.BACK, callback_data=f"adm:bd:v:{bid}")],
        ]
        await render_screen_message(
            query, f"{ic.WARN} Удалить VIP-пакет <b>{html.escape(bd.title)}</b>?", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )

    @router.callback_query(F.data.startswith("adm:bd:delc:"))
    async def bundle_del_exec(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            bid = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        store.delete_bundle(bid)
        await _safe_answer(query, "VIP-пакет удалён")
        await bundles_list(query, state)

    # Localized bundle editor + Live Preview
    @router.callback_query(F.data.startswith("adm:bdl:"))
    async def bundle_loc_open(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_bid, lang = query.data.split(":", 3)
            bd = store.bundle(int(raw_bid))
        except ValueError:
            return
        if not bd or lang not in LANGUAGES:
            return
        await state.clear()
        await _safe_answer(query)
        text, markup = _bundle_locale_view(store, bd, lang)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:bdp:"))
    async def bundle_loc_preview(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_bid, lang = query.data.split(":", 3)
            bd = store.bundle(int(raw_bid))
        except ValueError:
            return
        if not bd or lang not in LANGUAGES:
            return
        await _safe_answer(query)
        view = build_bundle_view(store, bd, lang)
        rows = list(view.markup.inline_keyboard[:-1]) if view.markup else []
        rows.append([make_button("Закрыть превью", icon=ic.BACK, callback_data=f"adm:bdl:{bd.id}:{lang}")])
        await render_screen_message(
            query,
            view.text,
            media_type=view.media_type,
            media_file_id=view.media_file_id,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data.startswith("adm:bdt:"))
    async def bundle_title_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_bid, lang = query.data.split(":", 3)
            bid = int(raw_bid)
        except ValueError:
            return
        if lang not in LANGUAGES:
            return
        await _safe_answer(query)
        await state.update_data(bundle_id=bid, lang=lang)
        await state.set_state(AdminState.BUNDLE_TITLE)
        await render_screen_message(
            query,
            f"{ic.EDIT} Отправьте название VIP-пакета ({LANGUAGE_NAMES[lang]}).",
            reply_markup=_cancel_markup(f"adm:bdl:{bid}:{lang}"),
        )

    @router.message(AdminState.BUNDLE_TITLE, owner_filter, _AdminTextFilter())
    async def bundle_title_save(message: Message, state: FSMContext) -> None:
        if not message.text:
            return
        data = await state.get_data()
        bid, lang = int(data["bundle_id"]), data["lang"]
        try:
            store.set_bundle_locale(bid, lang, title=message.text.strip())
            if lang == store.default_lang():
                store.update_bundle(bid, title=message.text.strip())
        except ValueError as exc:
            await message.answer(str(exc), reply_markup=_cancel_markup(f"adm:bdl:{bid}:{lang}"))
            return
        await state.clear()
        bd = store.bundle(bid)
        if bd:
            text, markup = _bundle_locale_view(store, bd, lang, notice="Название сохранено")
            await render_screen_message(message, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:bdd:"))
    async def bundle_desc_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_bid, lang = query.data.split(":", 3)
            bid = int(raw_bid)
        except ValueError:
            return
        if lang not in LANGUAGES:
            return
        await _safe_answer(query)
        await state.update_data(bundle_id=bid, lang=lang)
        await state.set_state(AdminState.BUNDLE_DESC)
        await render_screen_message(
            query,
            f"{ic.EDIT} Отправьте описание VIP-пакета ({LANGUAGE_NAMES[lang]}), можно с HTML и <b>премиум-эмодзи</b>.",
            reply_markup=_cancel_markup(f"adm:bdl:{bid}:{lang}"),
        )

    @router.message(AdminState.BUNDLE_DESC, owner_filter, _AdminTextFilter())
    async def bundle_desc_save(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        bid, lang = int(data["bundle_id"]), data["lang"]
        rich_desc = extract_html(message)
        try:
            store.set_bundle_locale(bid, lang, description=rich_desc)
            if lang == store.default_lang():
                store.update_bundle(bid, description=rich_desc)
        except ValueError as exc:
            await message.answer(str(exc), reply_markup=_cancel_markup(f"adm:bdl:{bid}:{lang}"))
            return
        await state.clear()
        bd = store.bundle(bid)
        if bd:
            text, markup = _bundle_locale_view(store, bd, lang, notice="Описание сохранено")
            await render_screen_message(message, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:bdm:"))
    async def bundle_media_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_bid, lang = query.data.split(":", 3)
            bid = int(raw_bid)
        except ValueError:
            return
        if lang not in LANGUAGES:
            return
        await _safe_answer(query)
        await state.update_data(bundle_id=bid, lang=lang)
        await state.set_state(AdminState.BUNDLE_MEDIA)
        await render_screen_message(
            query,
            f"{ic.PHOTO} Пришлите <b>фото, видео или GIF</b> для VIP-пакета ({LANGUAGE_NAMES[lang]}).",
            reply_markup=_cancel_markup(f"adm:bdl:{bid}:{lang}"),
        )

    @router.message(AdminState.BUNDLE_MEDIA, owner_filter, F.photo | F.video | F.animation)
    async def bundle_media_save(message: Message, state: FSMContext) -> None:
        media = extract_media(message)
        if not media:
            return
        data = await state.get_data()
        bid, lang = int(data["bundle_id"]), data["lang"]
        store.set_bundle_locale(bid, lang, media_type=media[0], media_file_id=media[1])
        await state.clear()
        bd = store.bundle(bid)
        if bd:
            text, markup = _bundle_locale_view(store, bd, lang, notice="Обложка сохранена")
            await render_screen_message(message, text, reply_markup=markup)

    @router.message(AdminState.BUNDLE_MEDIA, owner_filter)
    async def bundle_media_wrong(message: Message, state: FSMContext) -> None:
        if message.text and message.text.startswith("/"):
            return
        data = await state.get_data()
        await message.answer(
            "Пришлите фото, видео или GIF.",
            reply_markup=_cancel_markup(f"adm:bdl:{data['bundle_id']}:{data['lang']}"),
        )

    @router.callback_query(F.data.startswith("adm:bdmc:"))
    async def bundle_media_copy(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_bid, lang = query.data.split(":", 3)
            bid = int(raw_bid)
        except ValueError:
            return
        if lang not in LANGUAGES:
            return
        ok = store.copy_bundle_media_to_all(bid, lang)
        await _safe_answer(
            query,
            f"Обложка применена ко всем {len(LANGUAGES)} языкам!" if ok else "Сначала загрузите обложку",
            alert=not ok,
        )
        bd = store.bundle(bid)
        if bd:
            text, markup = _bundle_locale_view(
                store, bd, lang, notice=f"Обложка применена ко всем {len(LANGUAGES)} языкам" if ok else ""
            )
            await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:bdmd:"))
    async def bundle_media_del(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_bid, lang = query.data.split(":", 3)
            bid = int(raw_bid)
        except ValueError:
            return
        if lang not in LANGUAGES:
            return
        store.set_bundle_locale(bid, lang, media_type=None, media_file_id=None)
        await _safe_answer(query, "Обложка удалена")
        bd = store.bundle(bid)
        if bd:
            text, markup = _bundle_locale_view(store, bd, lang, notice="Обложка удалена")
            await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:bda:"))
    async def bundle_autotranslate(query: CallbackQuery) -> None:
        if not _is_owner_callback(query, owners) or not query.data:
            return
        try:
            _, _, raw_bid, lang = query.data.split(":", 3)
            bid = int(raw_bid)
        except ValueError:
            return
        bd = store.bundle(bid)
        if not bd or lang not in LANGUAGES:
            return
        loc = store.bundle_locale(bid, lang)
        src_title = (loc.title if loc and loc.title else None) or bd.title
        src_desc = (loc.description if loc and loc.description else None) or bd.description
        await _safe_answer(query, f"Перевожу VIP-пакет на {len(LANGUAGES) - 1} языков…")
        titles, failed_t = await translate_to_all(src_title, lang, is_html=False, context="title")
        descs, failed_d = (
            await translate_to_all(src_desc, lang, is_html=True, context="description") if src_desc else ({}, [])
        )
        save_failed: list[str] = []
        for tlang in LANGUAGES:
            if tlang == lang:
                continue
            kw: dict[str, Any] = {}
            if tlang in titles:
                kw["title"] = titles[tlang].strip()[:80]
            if tlang in descs:
                kw["description"] = descs[tlang]
            if kw:
                try:
                    store.set_bundle_locale(bid, tlang, **kw)
                except ValueError:
                    save_failed.append(tlang)
        failed = sorted(set(failed_t) | set(failed_d) | set(save_failed))
        note = "Переведено на остальные языки" + (f" (ошибки: {', '.join(failed)})" if failed else "")
        text, markup = _bundle_locale_view(store, bd, lang, notice=note)
        await render_screen_message(query, text, reply_markup=markup)

    return router
