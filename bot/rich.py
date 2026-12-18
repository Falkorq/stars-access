"""Rich Telegram HTML, premium emoji, button styles, and smart media rendering."""
from __future__ import annotations

import html as html_lib
import logging
import re
from contextlib import suppress
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    CallbackQuery,
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaAnimation,
    InputMediaPhoto,
    InputMediaVideo,
    Message,
)

from .icons import Icon

LOGGER = logging.getLogger(__name__)

VALID_BUTTON_STYLES = frozenset({"primary", "success", "danger"})
VALID_MEDIA_TYPES = frozenset({"photo", "video", "animation"})

STYLE_LABELS: dict[str | None, str] = {
    None: "Стандартный",
    "": "Стандартный",
    "primary": "Синий (primary)",
    "success": "Зелёный (success)",
    "danger": "Красный (danger)",
}

_TG_EMOJI_RE = re.compile(r"<tg-emoji\b[^>]*>(.*?)</tg-emoji>", re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CUSTOM_EMOJI_ID_RE = re.compile(r"^\d{10,25}$")
_CAPTION_LIMIT = 1024


def strip_html_tags(text: str) -> str:
    """Strip HTML tags and unescape entities for plain-text length/preview checks."""
    return html_lib.unescape(_HTML_TAG_RE.sub("", text))


def visible_len(text: str) -> int:
    """Return the Telegram-visible character length of an HTML-formatted message."""
    return len(strip_html_tags(text))


def clean_style(style: str | None) -> str | None:
    if style in VALID_BUTTON_STYLES:
        return style
    return None


def clean_emoji_id(emoji_id: str | Icon | None) -> str | None:
    if isinstance(emoji_id, Icon):
        return emoji_id.id
    if not emoji_id:
        return None
    raw = str(emoji_id).strip()
    return raw if _CUSTOM_EMOJI_ID_RE.fullmatch(raw) else None


def extract_html(message: Message) -> str:
    """Extract Telegram HTML preserving formatting and <tg-emoji> tags for both text and caption."""
    if message.text is not None or message.caption is not None:
        return message.html_text.strip()
    return ""


def plain_alert(text: str, limit: int = 200) -> str:
    """Strip HTML / <tg-emoji> tags and cap length for Telegram plain-text callback alerts."""
    cleaned = strip_html_tags(text).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(1, limit - 1)].rstrip() + "…"


def extract_media(message: Message) -> tuple[str, str] | None:
    """Return (media_type, file_id) from a photo, video, or animation message."""
    if message.photo:
        return "photo", message.photo[-1].file_id
    if message.video:
        return "video", message.video.file_id
    if message.animation:
        return "animation", message.animation.file_id
    return None


def extract_first_custom_emoji_id(message: Message) -> str | None:
    """Extract the first premium custom_emoji_id from message entities or plain numeric text."""
    entities = message.entities or message.caption_entities or []
    for entity in entities:
        if entity.type == "custom_emoji" and entity.custom_emoji_id:
            return str(entity.custom_emoji_id)
    text = (message.text or "").strip()
    if _CUSTOM_EMOJI_ID_RE.fullmatch(text):
        return text
    return None


def extract_button_label_and_emoji(message: Message) -> tuple[str, str | None]:
    """Parse admin input for a button label, auto-extracting a leading premium emoji."""
    original = message.text or ""
    raw = original.strip()
    if not raw:
        return "", None
    leading_ws = len(original) - len(original.lstrip())
    leading_ws_utf16 = len(original[:leading_ws].encode("utf-16-le")) // 2
    entities = message.entities or []
    emoji_id: str | None = None
    leading_entity = None
    for entity in entities:
        if entity.type == "custom_emoji" and entity.custom_emoji_id:
            emoji_id = str(entity.custom_emoji_id)
            if entity.offset == leading_ws_utf16:
                leading_entity = entity
            break
    if leading_entity is not None:
        utf16 = original.encode("utf-16-le")
        cut = (leading_entity.offset + leading_entity.length) * 2
        remainder = utf16[cut:].decode("utf-16-le", errors="ignore").strip()
        if remainder:
            return remainder, emoji_id
    return raw, emoji_id


def make_button(
    text: str,
    *,
    callback_data: str | None = None,
    url: str | None = None,
    copy_text: str | None = None,
    switch_inline_query: str | None = None,
    emoji_id: str | Icon | None = None,
    icon: Icon | str | None = None,
    style: str | None = None,
) -> InlineKeyboardButton:
    """Build an InlineKeyboardButton with optional Bot API 9.4 custom emoji & color style."""
    kwargs: dict[str, Any] = {"text": str(text)}
    safe_emoji = clean_emoji_id(emoji_id if emoji_id is not None else icon)
    safe_style = clean_style(style)
    if safe_emoji:
        kwargs["icon_custom_emoji_id"] = safe_emoji
    if safe_style:
        kwargs["style"] = safe_style
    if callback_data is not None:
        kwargs["callback_data"] = callback_data
    elif url is not None:
        kwargs["url"] = url
    elif copy_text is not None:
        kwargs["copy_text"] = CopyTextButton(text=copy_text)
    elif switch_inline_query is not None:
        kwargs["switch_inline_query"] = switch_inline_query
    return InlineKeyboardButton(**kwargs)


def strip_tg_emoji_tags(html: str) -> str:
    """Replace <tg-emoji emoji-id="...">X</tg-emoji> with plain fallback X."""
    return _TG_EMOJI_RE.sub(r"\1", html)


def strip_custom_emojis_from_markup(
    markup: InlineKeyboardMarkup | None, *, strip_style: bool = False
) -> InlineKeyboardMarkup | None:
    """Return a copy of InlineKeyboardMarkup without icon_custom_emoji_id (and optionally style)."""
    if markup is None:
        return None
    rows: list[list[InlineKeyboardButton]] = []
    for row in markup.inline_keyboard:
        new_row: list[InlineKeyboardButton] = []
        for btn in row:
            data = btn.model_dump(exclude_none=True)
            data.pop("icon_custom_emoji_id", None)
            if strip_style:
                data.pop("style", None)
            new_row.append(InlineKeyboardButton(**data))
        rows.append(new_row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _is_not_modified(exc: TelegramBadRequest) -> bool:
    return "message is not modified" in str(exc).lower()


def _is_parse_error(exc: TelegramBadRequest) -> bool:
    return "can't parse entities" in str(exc).lower()


def _is_emoji_or_button_error(exc: TelegramBadRequest) -> bool:
    msg = str(exc).lower()
    return any(
        needle in msg
        for needle in (
            "custom emoji",
            "custom_emoji",
            "icon_custom_emoji",
            "document_invalid",
            "button_invalid",
            "style",
            "can't use",
        )
    )


def _build_input_media(media_type: str, file_id: str, caption: str) -> Any:
    if media_type == "photo":
        return InputMediaPhoto(media=file_id, caption=caption, parse_mode="HTML")
    if media_type == "video":
        return InputMediaVideo(media=file_id, caption=caption, parse_mode="HTML")
    if media_type == "animation":
        return InputMediaAnimation(media=file_id, caption=caption, parse_mode="HTML")
    raise ValueError(f"Unsupported media_type: {media_type}")


def _message_has_media(message: Message) -> bool:
    return bool(message.photo or message.video or message.animation or message.document)


async def send_rich_message(
    bot: Bot,
    chat_id: int,
    text: str,
    *,
    media_type: str | None = None,
    media_file_id: str | None = None,
    reply_markup: InlineKeyboardMarkup | None = None,
    disable_web_page_preview: bool = True,
) -> Message:
    """Send text or media with HTML + premium emoji, with graceful fallback on emoji rejection."""
    use_media = bool(media_type in VALID_MEDIA_TYPES and media_file_id)
    if use_media and visible_len(text) > _CAPTION_LIMIT:
        use_media = False

    async def _send(body: str, markup: InlineKeyboardMarkup | None) -> Message:
        if use_media and media_file_id:
            if media_type == "photo":
                return await bot.send_photo(
                    chat_id, media_file_id, caption=body, parse_mode="HTML", reply_markup=markup
                )
            if media_type == "video":
                return await bot.send_video(
                    chat_id, media_file_id, caption=body, parse_mode="HTML", reply_markup=markup
                )
            if media_type == "animation":
                return await bot.send_animation(
                    chat_id, media_file_id, caption=body, parse_mode="HTML", reply_markup=markup
                )
        return await bot.send_message(
            chat_id,
            body,
            parse_mode="HTML",
            reply_markup=markup,
            disable_web_page_preview=disable_web_page_preview,
        )

    try:
        return await _send(text, reply_markup)
    except TelegramBadRequest as exc:
        if _is_emoji_or_button_error(exc):
            LOGGER.warning("Custom emoji/style rejected by Telegram, falling back: %s", exc)
            drop_style = "style" in str(exc).lower() or "button_invalid" in str(exc).lower()
            return await _send(
                strip_tg_emoji_tags(text),
                strip_custom_emojis_from_markup(reply_markup, strip_style=drop_style),
            )
        if _is_parse_error(exc):
            LOGGER.warning("HTML parse error on send, falling back to plain escaped text: %s", exc)
            return await _send(html_lib.escape(strip_html_tags(text)), reply_markup)
        raise


async def render_screen_message(
    target: Message | CallbackQuery,
    text: str,
    *,
    media_type: str | None = None,
    media_file_id: str | None = None,
    reply_markup: InlineKeyboardMarkup | None = None,
    force_new: bool = False,
    disable_web_page_preview: bool = True,
) -> Message | None:
    """Smartly edit-in-place for CallbackQuery or send a new message for Message.

    Handles transitions between text and photo/video/animation seamlessly.
    """
    use_media = bool(media_type in VALID_MEDIA_TYPES and media_file_id and visible_len(text) <= _CAPTION_LIMIT)

    if isinstance(target, Message):
        bot = target.bot
        if bot is None:
            return None
        return await send_rich_message(
            bot,
            target.chat.id,
            text,
            media_type=media_type if use_media else None,
            media_file_id=media_file_id if use_media else None,
            reply_markup=reply_markup,
            disable_web_page_preview=disable_web_page_preview,
        )

    msg = target.message
    if not isinstance(msg, Message) or msg.bot is None:
        return None
    bot = msg.bot

    if force_new:
        return await send_rich_message(
            bot,
            msg.chat.id,
            text,
            media_type=media_type if use_media else None,
            media_file_id=media_file_id if use_media else None,
            reply_markup=reply_markup,
            disable_web_page_preview=disable_web_page_preview,
        )

    had_media = _message_has_media(msg)

    async def _edit(body: str, markup: InlineKeyboardMarkup | None) -> Message | None:
        if use_media and media_type and media_file_id:
            if had_media:
                result = await msg.edit_media(
                    media=_build_input_media(media_type, media_file_id, body),
                    reply_markup=markup,
                )
                return result if isinstance(result, Message) else msg
            with suppress(TelegramBadRequest):
                await msg.delete()
            return await send_rich_message(
                bot,
                msg.chat.id,
                body,
                media_type=media_type,
                media_file_id=media_file_id,
                reply_markup=markup,
                disable_web_page_preview=disable_web_page_preview,
            )
        if had_media:
            with suppress(TelegramBadRequest):
                await msg.delete()
            return await send_rich_message(
                bot,
                msg.chat.id,
                body,
                reply_markup=markup,
                disable_web_page_preview=disable_web_page_preview,
            )
        result = await msg.edit_text(
            body,
            parse_mode="HTML",
            reply_markup=markup,
            disable_web_page_preview=disable_web_page_preview,
        )
        return result if isinstance(result, Message) else msg

    try:
        return await _edit(text, reply_markup)
    except TelegramBadRequest as exc:
        if _is_not_modified(exc):
            return msg
        if _is_emoji_or_button_error(exc):
            LOGGER.warning("Custom emoji/style rejected on edit, falling back: %s", exc)
            drop_style = "style" in str(exc).lower() or "button_invalid" in str(exc).lower()
            try:
                return await _edit(
                    strip_tg_emoji_tags(text),
                    strip_custom_emojis_from_markup(reply_markup, strip_style=drop_style),
                )
            except TelegramBadRequest as retry_exc:
                if _is_not_modified(retry_exc):
                    return msg
                raise
        if _is_parse_error(exc):
            LOGGER.warning("HTML parse error on edit, falling back to plain escaped text: %s", exc)
            return await _edit(html_lib.escape(strip_html_tags(text)), reply_markup)
        return await send_rich_message(
            bot,
            msg.chat.id,
            text,
            media_type=media_type if use_media else None,
            media_file_id=media_file_id if use_media else None,
            reply_markup=reply_markup,
            disable_web_page_preview=disable_web_page_preview,
        )
