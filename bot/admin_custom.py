"""Owner customization flows for screens, media, premium emojis, buttons, and URL links (TgAndroidIcons)."""
from __future__ import annotations

import html
from contextlib import suppress
from typing import Any

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from . import icons as ic
from .i18n import (
    BUTTON_KEYS,
    BUTTON_LABELS_ADMIN,
    LANGUAGE_NAMES,
    LANGUAGE_SHORT,
    LANGUAGES,
    SCREEN_ICONS_ADMIN,
    SCREEN_KEYS,
    SCREEN_LABELS_ADMIN,
    SCREEN_PLACEHOLDERS,
    default_button_text,
    default_screen_text,
)
from .owners import OwnerSpec, normalize_owner_ids
from .rich import (
    STYLE_LABELS,
    extract_button_label_and_emoji,
    extract_first_custom_emoji_id,
    extract_html,
    extract_media,
    make_button,
    render_screen_message,
    strip_html_tags,
)
from .store import Store
from .translator import translate_to_all
from .ui import build_screen_preview, resolve_button


class CustomState(StatesGroup):
    SCREEN_TEXT = State()
    SCREEN_MEDIA = State()
    BUTTON_TEXT = State()
    BUTTON_EMOJI = State()
    LINK_TEXT = State()
    LINK_URL = State()


class _OwnerMsgFilter(BaseFilter):
    def __init__(self, owner_ids: OwnerSpec) -> None:
        self.owner_ids = normalize_owner_ids(owner_ids)

    async def __call__(self, message: Message) -> bool:
        return _is_owner_msg(message, self.owner_ids)


def _is_owner_msg(message: Message, owner_ids: OwnerSpec) -> bool:
    owners = owner_ids if isinstance(owner_ids, frozenset) else normalize_owner_ids(owner_ids)
    return bool(
        message.from_user
        and message.from_user.id in owners
        and message.chat
        and message.chat.type == "private"
    )


def _is_owner_cb(query: CallbackQuery, owner_ids: OwnerSpec) -> bool:
    owners = owner_ids if isinstance(owner_ids, frozenset) else normalize_owner_ids(owner_ids)
    return bool(
        query.from_user
        and query.from_user.id in owners
        and query.message
        and query.message.chat
        and query.message.chat.type == "private"
    )


async def _safe_ans(query: CallbackQuery, text: str = "", *, alert: bool = False) -> None:
    with suppress(TelegramAPIError):
        await query.answer(text, show_alert=alert)


def _cancel_markup(back_cb: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[make_button("Отмена", icon=ic.CLOSE_CIRCLE, callback_data=back_cb, style="danger")]]
    )


def _custom_hub_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [make_button(f"Экраны и тексты ({len(SCREEN_KEYS)})", icon=ic.PHOTO, callback_data="adm:scr:list", style="primary")],
        [make_button(f"Кнопки, эмодзи и цвета ({len(BUTTON_KEYS)})", icon=ic.SLIDERS, callback_data="adm:btn:list", style="primary")],
        [make_button("В панель", icon=ic.BACK, callback_data="adm:menu")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _screens_list_keyboard(store: Store) -> InlineKeyboardMarkup:
    dlang = store.default_lang()
    rows: list[list[InlineKeyboardButton]] = []
    pair: list[InlineKeyboardButton] = []
    for key in SCREEN_KEYS:
        cfgs = store.screens_for_key(key)
        custom_cnt = sum(1 for c in cfgs.values() if c.text or c.media_file_id)
        badge = f" ({custom_cnt})" if custom_cnt else ""
        pair.append(
            make_button(
                f"{SCREEN_LABELS_ADMIN[key]}{badge}",
                icon=SCREEN_ICONS_ADMIN.get(key, ic.PHOTO),
                callback_data=f"adm:scr:{key}:{dlang}",
            )
        )
        if len(pair) == 2:
            rows.append(pair)
            pair = []
    if pair:
        rows.append(pair)
    rows.append([make_button("К кастомизации", icon=ic.BACK, callback_data="adm:custom")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _buttons_list_keyboard(store: Store) -> InlineKeyboardMarkup:
    dlang = store.default_lang()
    rows: list[list[InlineKeyboardButton]] = []
    pair: list[InlineKeyboardButton] = []
    for key in BUTTON_KEYS:
        cfgs = store.buttons_for_key(key)
        custom_cnt = sum(1 for c in cfgs.values() if c.text or c.emoji_id is not None or c.style is not None)
        badge = f" ({custom_cnt})" if custom_cnt else ""
        pair.append(
            make_button(
                f"{BUTTON_LABELS_ADMIN[key]}{badge}",
                icon=ic.DEFAULT_BUTTON_ICONS.get(key, ic.STAR_SPARKLE),
                callback_data=f"adm:btn:{key}:{dlang}",
            )
        )
        if len(pair) == 2:
            rows.append(pair)
            pair = []
    if pair:
        rows.append(pair)
    rows.append([make_button("К кастомизации", icon=ic.BACK, callback_data="adm:custom")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _screen_editor_view(
    store: Store, screen_key: str, lang: str, *, notice: str = ""
) -> tuple[str, InlineKeyboardMarkup]:
    cfg = store.screen(screen_key, lang)
    all_cfgs = store.screens_for_key(screen_key)
    links = store.screen_links(screen_key, lang)

    effective_text = (cfg.text if cfg and cfg.text else None) or default_screen_text(lang, screen_key)
    is_custom_text = bool(cfg and cfg.text)
    media_str = f"{cfg.media_type} (активно)" if (cfg and cfg.media_type and cfg.media_file_id) else "нет"
    placeholders = SCREEN_PLACEHOLDERS.get(screen_key, "")
    ph_line = f"\nПеременные: <code>{html.escape(placeholders)}</code>" if placeholders else ""
    scr_ic = SCREEN_ICONS_ADMIN.get(screen_key, ic.PALETTE)

    plain_preview = strip_html_tags(effective_text).strip()
    preview_snippet = plain_preview if len(plain_preview) <= 350 else plain_preview[:350].rstrip() + "…"
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""
    text = (
        f"{header_notice}"
        f"{scr_ic} <b>Экран · {SCREEN_LABELS_ADMIN.get(screen_key, screen_key)}</b>\n"
        f"<blockquote>"
        f"Язык: <b>{LANGUAGE_NAMES[lang]}</b>\n"
        f"Текст: {'кастомный' if is_custom_text else 'по умолчанию'} · Медиа: <b>{media_str}</b> · URL-кнопок: <b>{len(links)}</b>"
        f"{ph_line}"
        f"</blockquote>\n\n"
        f"<b>Текущий текст:</b>\n{html.escape(preview_snippet)}"
    )

    rows: list[list[InlineKeyboardButton]] = []
    lang_row_1: list[InlineKeyboardButton] = []
    lang_row_2: list[InlineKeyboardButton] = []
    half = (len(LANGUAGES) + 1) // 2
    for idx, code in enumerate(LANGUAGES):
        c = all_cfgs.get(code)
        dot = " ·" if (c and (c.text or c.media_file_id)) else ""
        btn = make_button(
            f"{LANGUAGE_SHORT[code]}{dot}",
            icon=ic.CHECK if code == lang else None,
            callback_data=f"adm:scr:{screen_key}:{code}",
            style="primary" if code == lang else None,
        )
        (lang_row_1 if idx < half else lang_row_2).append(btn)
    rows.extend([lang_row_1, lang_row_2])

    rows.append(
        [
            make_button("Текст", icon=ic.EDIT, callback_data=f"adm:scrt:{screen_key}:{lang}"),
            make_button("Медиа", icon=ic.PHOTO, callback_data=f"adm:scrm:{screen_key}:{lang}"),
        ]
    )
    if cfg and cfg.media_file_id:
        rows.append(
            [
                make_button(f"Медиа на {len(LANGUAGES)} яз.", icon=ic.CLIP, callback_data=f"adm:scrmc:{screen_key}:{lang}"),
                make_button("Убрать медиа", icon=ic.TRASH, callback_data=f"adm:scrmd:{screen_key}:{lang}", style="danger"),
            ]
        )
    rows.append(
        [
            make_button(
                f"Автоперевод на др. {len(LANGUAGES) - 1} яз.",
                icon=ic.GLOBE,
                callback_data=f"adm:scra:{screen_key}:{lang}",
                style="success",
            )
        ]
    )
    rows.append(
        [
            make_button(f"URL-кнопки ({len(links)})", icon=ic.LINK, callback_data=f"adm:lnks:{screen_key}:{lang}"),
            make_button("Превью", icon=ic.EYE, callback_data=f"adm:scrp:{screen_key}:{lang}", style="primary"),
        ]
    )
    rows.append(
        [
            make_button("Сбросить язык", icon=ic.RESET, callback_data=f"adm:scrr:{screen_key}:{lang}", style="danger"),
            make_button("К экранам", icon=ic.BACK, callback_data="adm:scr:list"),
        ]
    )
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def _button_editor_view(
    store: Store, button_key: str, lang: str, *, notice: str = ""
) -> tuple[str, InlineKeyboardMarkup]:
    all_cfgs = store.buttons_for_key(button_key)
    eff_text, eff_emoji, eff_style = resolve_button(store, button_key, lang)
    emoji_str = f"<code>{eff_emoji}</code>" if eff_emoji else "отключён"
    style_str = STYLE_LABELS.get(eff_style, "Стандартный")
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""

    text = (
        f"{header_notice}"
        f"{ic.SLIDERS} <b>Кнопка · {BUTTON_LABELS_ADMIN.get(button_key, button_key)}</b>\n"
        f"<blockquote>"
        f"Язык: <b>{LANGUAGE_NAMES[lang]}</b>\n"
        f"Текст: <b>{html.escape(eff_text)}</b>\n"
        f"Прем-эмодзи ID: {emoji_str}\n"
        f"Цвет кнопки: <b>{style_str}</b>"
        f"</blockquote>\n\n"
        f"<i>Верхняя кнопка ниже показывает реальный вид. Если отправить текст с прем-эмодзи в начале, "
        f"бот сам установит его иконкой кнопки.</i>"
    )

    rows: list[list[InlineKeyboardButton]] = [
        [make_button(eff_text, callback_data="adm:noop", emoji_id=eff_emoji, style=eff_style)]
    ]
    lang_row_1: list[InlineKeyboardButton] = []
    lang_row_2: list[InlineKeyboardButton] = []
    half = (len(LANGUAGES) + 1) // 2
    for idx, code in enumerate(LANGUAGES):
        c = all_cfgs.get(code)
        dot = " ·" if (c and (c.text or c.emoji_id is not None or c.style is not None)) else ""
        btn = make_button(
            f"{LANGUAGE_SHORT[code]}{dot}",
            icon=ic.CHECK if code == lang else None,
            callback_data=f"adm:btn:{button_key}:{code}",
            style="primary" if code == lang else None,
        )
        (lang_row_1 if idx < half else lang_row_2).append(btn)
    rows.extend([lang_row_1, lang_row_2])

    rows.append(
        [
            make_button("Текст", icon=ic.EDIT, callback_data=f"adm:btnt:{button_key}:{lang}"),
            make_button("Прем-эмодзи", icon=ic.STAR_SPARKLE, callback_data=f"adm:btne:{button_key}:{lang}"),
        ]
    )
    if eff_emoji:
        rows.append(
            [make_button("Убрать эмодзи", icon=ic.TRASH, callback_data=f"adm:btned:{button_key}:{lang}", style="danger")]
        )
    rows.append(
        [
            make_button("Обыч.", callback_data=f"adm:btns:{button_key}:{lang}:none"),
            make_button("Синий", callback_data=f"adm:btns:{button_key}:{lang}:primary", style="primary"),
            make_button("Зелён.", callback_data=f"adm:btns:{button_key}:{lang}:success", style="success"),
            make_button("Красн.", callback_data=f"adm:btns:{button_key}:{lang}:danger", style="danger"),
        ]
    )
    rows.append(
        [
            make_button(
                f"Автоперевод + стиль на {len(LANGUAGES) - 1} яз.",
                icon=ic.GLOBE,
                callback_data=f"adm:btna:{button_key}:{lang}",
                style="success",
            )
        ]
    )
    rows.append(
        [
            make_button("Сбросить", icon=ic.RESET, callback_data=f"adm:btnr:{button_key}:{lang}", style="danger"),
            make_button("К кнопкам", icon=ic.BACK, callback_data="adm:btn:list"),
        ]
    )
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def _links_view(
    store: Store, screen_key: str, lang: str, *, notice: str = ""
) -> tuple[str, InlineKeyboardMarkup]:
    links = store.screen_links(screen_key, lang)
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""
    lines = [
        f"{header_notice}{ic.LINK} <b>URL-кнопки · {SCREEN_LABELS_ADMIN.get(screen_key, screen_key)} ({LANGUAGE_NAMES[lang]})</b>\n"
    ]
    rows: list[list[InlineKeyboardButton]] = []
    if not links:
        lines.append("<blockquote>Нет добавленных URL-кнопок (например, «Поддержка», «Отзывы», «Правила»).</blockquote>")
    else:
        body = [f"• <b>{html.escape(lnk.text)}</b> → {html.escape(lnk.url)}" for lnk in links]
        lines.append("<blockquote>" + "\n".join(body) + "</blockquote>")
        for lnk in links:
            rows.append(
                [
                    make_button(
                        f"Удалить · {lnk.text}",
                        icon=ic.TRASH,
                        callback_data=f"adm:lnkd:{lnk.id}:{screen_key}:{lang}",
                        style="danger",
                    )
                ]
            )
        rows.append(
            [
                make_button(
                    f"Перевести URL-кнопки на {len(LANGUAGES) - 1} яз.",
                    icon=ic.GLOBE,
                    callback_data=f"adm:lnka5:{screen_key}:{lang}",
                    style="primary",
                )
            ]
        )
    rows.append(
        [make_button("Добавить URL-кнопку", icon=ic.PLUS_CIRCLE, callback_data=f"adm:lnka:{screen_key}:{lang}", style="success")]
    )
    rows.append([make_button("К экрану", icon=ic.BACK, callback_data=f"adm:scr:{screen_key}:{lang}")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


def build_custom_admin_router(owner_id: OwnerSpec, store: Store) -> Router:
    router = Router(name="admin_custom")
    owners = normalize_owner_ids(owner_id)
    owner_msg = _OwnerMsgFilter(owners)

    @router.callback_query(F.data == "adm:noop")
    async def noop(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners):
            return
        await _safe_ans(query, "Демо-кнопка")

    @router.callback_query(F.data == "adm:custom")
    async def custom_hub(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await state.clear()
        await _safe_ans(query)
        await render_screen_message(
            query,
            f"{ic.PALETTE} <b>Кастомизация интерфейса ({len(LANGUAGES)} языков)</b>\n\n"
            f"<blockquote>"
            f"Базовая тема: <a href=\"{ic.PACK_URL}\">{ic.PACK_NAME}</a>.\n"
            f"Вы можете изменять тексты (HTML + прем-эмодзи), медиа (фото/видео/GIF), "
            f"иконки и цвета кнопок Bot API 9.4 и дополнительные URL-кнопки под каждый язык."
            f"</blockquote>",
            reply_markup=_custom_hub_keyboard(),
        )

    # ------------------------------------------------------------------
    # Screens
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "adm:scr:list")
    async def screens_list(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await state.clear()
        await _safe_ans(query)
        await render_screen_message(
            query,
            f"{ic.PHOTO} <b>Настройка экранов</b>\n<i>В скобках указано число изменённых языков.</i>",
            reply_markup=_screens_list_keyboard(store),
        )

    @router.callback_query(F.data.startswith("adm:scr:"))
    async def screen_open(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":")
        if len(parts) != 4:
            return
        _, _, screen_key, lang = parts
        if screen_key not in SCREEN_KEYS or lang not in LANGUAGES:
            return
        await state.clear()
        await _safe_ans(query)
        text, markup = _screen_editor_view(store, screen_key, lang)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:scrt:"))
    async def screen_edit_text_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, screen_key, lang = parts
        if screen_key not in SCREEN_KEYS or lang not in LANGUAGES:
            return
        await _safe_ans(query)
        await state.set_state(CustomState.SCREEN_TEXT)
        await state.update_data(screen_key=screen_key, lang=lang)
        ph = SCREEN_PLACEHOLDERS.get(screen_key, "")
        ph_hint = f"\nПеременные: <code>{html.escape(ph)}</code>" if ph else ""
        await render_screen_message(
            query,
            f"{ic.EDIT} <b>Новый текст · {SCREEN_LABELS_ADMIN.get(screen_key)} ({LANGUAGE_NAMES[lang]})</b>\n\n"
            "Отправьте сообщение с любым форматированием и <b>премиум-эмодзи</b> прямо из Telegram."
            f"{ph_hint}",
            reply_markup=_cancel_markup(f"adm:scr:{screen_key}:{lang}"),
        )

    @router.message(CustomState.SCREEN_TEXT, owner_msg, F.text, ~F.text.startswith("/"))
    async def screen_edit_text_save(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        screen_key, lang = data["screen_key"], data["lang"]
        try:
            store.set_screen_text(screen_key, lang, extract_html(message))
        except ValueError as exc:
            await message.answer(str(exc), reply_markup=_cancel_markup(f"adm:scr:{screen_key}:{lang}"))
            return
        await state.clear()
        text, markup = _screen_editor_view(store, screen_key, lang, notice="Текст экрана сохранён")
        await render_screen_message(message, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:scrm:"))
    async def screen_edit_media_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, screen_key, lang = parts
        if screen_key not in SCREEN_KEYS or lang not in LANGUAGES:
            return
        await _safe_ans(query)
        await state.set_state(CustomState.SCREEN_MEDIA)
        await state.update_data(screen_key=screen_key, lang=lang)
        await render_screen_message(
            query,
            f"{ic.PHOTO} <b>Медиа · {SCREEN_LABELS_ADMIN.get(screen_key)} ({LANGUAGE_NAMES[lang]})</b>\n\n"
            "Пришлите <b>фото, видео или GIF</b>.",
            reply_markup=_cancel_markup(f"adm:scr:{screen_key}:{lang}"),
        )

    @router.message(CustomState.SCREEN_MEDIA, owner_msg, F.photo | F.video | F.animation)
    async def screen_edit_media_save(message: Message, state: FSMContext) -> None:
        media = extract_media(message)
        if not media:
            return
        data = await state.get_data()
        screen_key, lang = data["screen_key"], data["lang"]
        store.set_screen_media(screen_key, lang, media[0], media[1])
        await state.clear()
        text, markup = _screen_editor_view(store, screen_key, lang, notice="Медиа сохранено")
        await render_screen_message(message, text, reply_markup=markup)

    @router.message(CustomState.SCREEN_MEDIA, owner_msg)
    async def screen_edit_media_wrong(message: Message, state: FSMContext) -> None:
        if message.text and message.text.startswith("/"):
            return
        data = await state.get_data()
        await message.answer(
            "Нужно отправить фото, видео или GIF.",
            reply_markup=_cancel_markup(f"adm:scr:{data['screen_key']}:{data['lang']}"),
        )

    @router.callback_query(F.data.startswith("adm:scrmd:"))
    async def screen_delete_media(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, screen_key, lang = parts
        if screen_key not in SCREEN_KEYS or lang not in LANGUAGES:
            return
        store.set_screen_media(screen_key, lang, None, None)
        await _safe_ans(query, "Медиа удалено")
        text, markup = _screen_editor_view(store, screen_key, lang, notice="Медиа удалено")
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:scrmc:"))
    async def screen_copy_media_all(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, screen_key, lang = parts
        if screen_key not in SCREEN_KEYS or lang not in LANGUAGES:
            return
        ok = store.copy_screen_media_to_all(screen_key, lang)
        await _safe_ans(
            query,
            f"Медиа скопировано на все {len(LANGUAGES)} языков!" if ok else "Сначала загрузите медиа",
            alert=not ok,
        )
        text, markup = _screen_editor_view(
            store, screen_key, lang, notice=f"Медиа применено ко всем {len(LANGUAGES)} языкам" if ok else ""
        )
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:scra:"))
    async def screen_autotranslate(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, screen_key, lang = parts
        if screen_key not in SCREEN_KEYS or lang not in LANGUAGES:
            return
        cfg = store.screen(screen_key, lang)
        source_text = (cfg.text if cfg and cfg.text else None) or default_screen_text(lang, screen_key)
        await _safe_ans(query, f"Перевожу на остальные {len(LANGUAGES) - 1} языков…")
        translated, failed = await translate_to_all(source_text, lang, is_html=True, context="screen")
        saved = 0
        for tlang, ttext in translated.items():
            try:
                store.set_screen_text(screen_key, tlang, ttext)
                saved += 1
            except ValueError:
                failed.append(tlang)
        note = f"Переведено на {saved} яз." + (f" (ошибки: {', '.join(sorted(set(failed)))})" if failed else "")
        text, markup = _screen_editor_view(store, screen_key, lang, notice=note)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:scrp:"))
    async def screen_preview(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, screen_key, lang = parts
        if screen_key not in SCREEN_KEYS or lang not in LANGUAGES:
            return
        await _safe_ans(query)
        view = build_screen_preview(store, screen_key, lang)
        await render_screen_message(
            query,
            view.text,
            media_type=view.media_type,
            media_file_id=view.media_file_id,
            reply_markup=view.markup,
        )

    @router.callback_query(F.data.startswith("adm:scrr:"))
    async def screen_reset(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, screen_key, lang = parts
        if screen_key not in SCREEN_KEYS or lang not in LANGUAGES:
            return
        store.reset_screen(screen_key, lang)
        await _safe_ans(query, "Сброшено к умолчанию")
        text, markup = _screen_editor_view(store, screen_key, lang, notice="Экран сброшен к теме по умолчанию")
        await render_screen_message(query, text, reply_markup=markup)

    # ------------------------------------------------------------------
    # Custom URL Links per Screen
    # ------------------------------------------------------------------

    @router.callback_query(F.data.startswith("adm:lnks:"))
    async def links_open(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, screen_key, lang = parts
        if screen_key not in SCREEN_KEYS or lang not in LANGUAGES:
            return
        await state.clear()
        await _safe_ans(query)
        text, markup = _links_view(store, screen_key, lang)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:lnka:"))
    async def link_add_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, screen_key, lang = parts
        if screen_key not in SCREEN_KEYS or lang not in LANGUAGES:
            return
        await _safe_ans(query)
        await state.set_state(CustomState.LINK_TEXT)
        await state.update_data(screen_key=screen_key, lang=lang)
        await render_screen_message(
            query,
            f"{ic.EDIT} Отправьте название URL-кнопки (можно с <b>премиум-эмодзи</b> в начале, например «Поддержка»).",
            reply_markup=_cancel_markup(f"adm:lnks:{screen_key}:{lang}"),
        )

    @router.message(CustomState.LINK_TEXT, owner_msg, F.text, ~F.text.startswith("/"))
    async def link_add_text(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        label, emoji_id = extract_button_label_and_emoji(message)
        if not label or len(label) > 64:
            await message.answer(
                "Название должно быть от 1 до 64 символов.",
                reply_markup=_cancel_markup(f"adm:lnks:{data['screen_key']}:{data['lang']}"),
            )
            return
        await state.update_data(link_text=label, link_emoji_id=emoji_id)
        await state.set_state(CustomState.LINK_URL)
        await message.answer(
            "Отправьте ссылку (https://... или tg://...).",
            reply_markup=_cancel_markup(f"adm:lnks:{data['screen_key']}:{data['lang']}"),
        )

    @router.message(CustomState.LINK_URL, owner_msg, F.text, ~F.text.startswith("/"))
    async def link_add_url(message: Message, state: FSMContext) -> None:
        if not message.text:
            return
        data = await state.get_data()
        try:
            store.add_screen_link(
                data["screen_key"],
                data["lang"],
                data["link_text"],
                message.text.strip(),
                emoji_id=data.get("link_emoji_id"),
            )
        except ValueError as exc:
            await message.answer(str(exc), reply_markup=_cancel_markup(f"adm:lnks:{data['screen_key']}:{data['lang']}"))
            return
        await state.clear()
        text, markup = _links_view(store, data["screen_key"], data["lang"], notice="URL-кнопка добавлена")
        await render_screen_message(message, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:lnka5:"))
    async def links_autotranslate(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, screen_key, lang = parts
        if screen_key not in SCREEN_KEYS or lang not in LANGUAGES:
            return
        links = store.screen_links(screen_key, lang)
        if not links:
            await _safe_ans(query, "Нет кнопок для перевода", alert=True)
            return
        await _safe_ans(query, f"Перевожу URL-кнопки на {len(LANGUAGES) - 1} языков…")
        for lnk in links:
            translated, _ = await translate_to_all(lnk.text, lang, is_html=False, context="button")
            for tlang, ttext in translated.items():
                existing = store.screen_links(screen_key, tlang)
                if not any(e.url == lnk.url for e in existing):
                    clean_txt = ttext.strip()[:64]
                    if not clean_txt:
                        continue
                    try:
                        store.add_screen_link(
                            screen_key, tlang, clean_txt, lnk.url, emoji_id=lnk.emoji_id, style=lnk.style
                        )
                    except ValueError:
                        continue
        text, markup = _links_view(store, screen_key, lang, notice="URL-кнопки переведены на остальные языки")
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:lnkd:"))
    async def link_delete(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        try:
            _, _, raw_id, screen_key, lang = query.data.split(":", 4)
            link_id = int(raw_id)
        except ValueError:
            return
        if screen_key not in SCREEN_KEYS or lang not in LANGUAGES:
            return
        store.delete_screen_link(link_id)
        await _safe_ans(query, "Кнопка удалена")
        text, markup = _links_view(store, screen_key, lang, notice="URL-кнопка удалена")
        await render_screen_message(query, text, reply_markup=markup)

    # ------------------------------------------------------------------
    # System Buttons (text, premium emoji icon, color style)
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "adm:btn:list")
    async def buttons_list(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await state.clear()
        await _safe_ans(query)
        await render_screen_message(
            query,
            f"{ic.SLIDERS} <b>Настройка кнопок</b>\n"
            f"Для каждой кнопки можно настроить текст ({len(LANGUAGES)} языков), <b>премиум-эмодзи</b> и <b>цвет</b>.",
            reply_markup=_buttons_list_keyboard(store),
        )

    @router.callback_query(F.data.startswith("adm:btn:"))
    async def button_open(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":")
        if len(parts) != 4:
            return
        _, _, button_key, lang = parts
        if button_key not in BUTTON_KEYS or lang not in LANGUAGES:
            return
        await state.clear()
        await _safe_ans(query)
        text, markup = _button_editor_view(store, button_key, lang)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:btnt:"))
    async def button_text_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, button_key, lang = parts
        if button_key not in BUTTON_KEYS or lang not in LANGUAGES:
            return
        await _safe_ans(query)
        await state.set_state(CustomState.BUTTON_TEXT)
        await state.update_data(button_key=button_key, lang=lang)
        await render_screen_message(
            query,
            f"{ic.EDIT} <b>Новый текст кнопки · {BUTTON_LABELS_ADMIN.get(button_key)} ({LANGUAGE_NAMES[lang]})</b>\n\n"
            "Если вставите премиум-эмодзи в начало, бот автоматически назначит его иконкой кнопки.",
            reply_markup=_cancel_markup(f"adm:btn:{button_key}:{lang}"),
        )

    @router.message(CustomState.BUTTON_TEXT, owner_msg, F.text, ~F.text.startswith("/"))
    async def button_text_save(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        button_key, lang = data["button_key"], data["lang"]
        label, emoji_id = extract_button_label_and_emoji(message)
        try:
            kwargs: dict[str, Any] = {"text": label}
            if emoji_id:
                kwargs["emoji_id"] = emoji_id
            store.set_button(button_key, lang, **kwargs)
        except ValueError as exc:
            await message.answer(str(exc), reply_markup=_cancel_markup(f"adm:btn:{button_key}:{lang}"))
            return
        await state.clear()
        text, markup = _button_editor_view(store, button_key, lang, notice="Текст кнопки обновлён")
        await render_screen_message(message, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:btne:"))
    async def button_emoji_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, button_key, lang = parts
        if button_key not in BUTTON_KEYS or lang not in LANGUAGES:
            return
        await _safe_ans(query)
        await state.set_state(CustomState.BUTTON_EMOJI)
        await state.update_data(button_key=button_key, lang=lang)
        await render_screen_message(
            query,
            f"{ic.STAR_SPARKLE} Отправьте <b>любой премиум-эмодзи</b> прямо из Telegram или его числовой <code>custom_emoji_id</code>.",
            reply_markup=_cancel_markup(f"adm:btn:{button_key}:{lang}"),
        )

    @router.message(CustomState.BUTTON_EMOJI, owner_msg, F.text, ~F.text.startswith("/"))
    async def button_emoji_save(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        button_key, lang = data["button_key"], data["lang"]
        emoji_id = extract_first_custom_emoji_id(message)
        if not emoji_id:
            await message.answer(
                "Не нашёл премиум-эмодзи в сообщении. Отправьте премиум-эмодзи или его числовой ID.",
                reply_markup=_cancel_markup(f"adm:btn:{button_key}:{lang}"),
            )
            return
        store.set_button(button_key, lang, emoji_id=emoji_id)
        await state.clear()
        text, markup = _button_editor_view(store, button_key, lang, notice="Премиум-эмодзи установлен")
        await render_screen_message(message, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:btned:"))
    async def button_emoji_clear(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, button_key, lang = parts
        if button_key not in BUTTON_KEYS or lang not in LANGUAGES:
            return
        store.set_button(button_key, lang, emoji_id="")
        await _safe_ans(query, "Эмодзи убран")
        text, markup = _button_editor_view(store, button_key, lang, notice="Эмодзи кнопки отключён")
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:btns:"))
    async def button_style_set(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 4)
        if len(parts) != 5:
            return
        _, _, button_key, lang, style_val = parts
        if button_key not in BUTTON_KEYS or lang not in LANGUAGES or style_val not in {"none", "primary", "success", "danger"}:
            return
        store.set_button(button_key, lang, style="" if style_val == "none" else style_val)
        await _safe_ans(query, "Цвет кнопки обновлён")
        text, markup = _button_editor_view(store, button_key, lang)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:btna:"))
    async def button_autotranslate(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, button_key, lang = parts
        if button_key not in BUTTON_KEYS or lang not in LANGUAGES:
            return
        _eff_text, eff_emoji, eff_style = resolve_button(store, button_key, lang)
        cfg = store.button(button_key, lang)
        source_text = (cfg.text if cfg and cfg.text else None) or default_button_text(lang, button_key)
        await _safe_ans(query, f"Перевожу кнопку на {len(LANGUAGES) - 1} языков…")
        translated, failed = await translate_to_all(source_text, lang, is_html=False, context="button")
        saved = 0
        for tlang, ttext in translated.items():
            clean_label = ttext.strip()
            if len(clean_label) > 64:
                clean_label = clean_label[:64].rstrip()
                # Avoid leaving a truncated {placeholder at the end
                open_b = clean_label.rfind("{")
                if open_b != -1 and clean_label.find("}", open_b) == -1:
                    clean_label = clean_label[:open_b].rstrip()
            if not clean_label:
                failed.append(tlang)
                continue
            try:
                store.set_button(
                    button_key,
                    tlang,
                    text=clean_label,
                    emoji_id=eff_emoji if eff_emoji is not None else "",
                    style=eff_style if eff_style is not None else "",
                )
                saved += 1
            except ValueError:
                failed.append(tlang)
        note = f"Переведено на {saved} яз." + (f" (ошибки: {', '.join(sorted(set(failed)))})" if failed else "")
        text, markup = _button_editor_view(store, button_key, lang, notice=note)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:btnr:"))
    async def button_reset(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, button_key, lang = parts
        if button_key not in BUTTON_KEYS or lang not in LANGUAGES:
            return
        store.reset_button(button_key, lang)
        await _safe_ans(query, "Кнопка сброшена")
        text, markup = _button_editor_view(store, button_key, lang, notice="Кнопка сброшена к теме TgAndroidIcons")
        await render_screen_message(query, text, reply_markup=markup)

    return router
