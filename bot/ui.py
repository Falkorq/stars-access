"""Dynamic, localized, TgAndroidIcons-themed customer screens and inline keyboards."""
from __future__ import annotations

import html
import time
import urllib.parse
from dataclasses import dataclass
from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from . import icons as ic
from .i18n import (
    DEFAULT_BUTTON_STYLES,
    LANGUAGE_NAMES,
    LANGUAGES,
    default_button_text,
    default_screen_text,
    format_date,
    safe_format,
    tr,
)
from .rich import make_button
from .store import Bundle, Channel, PromoCode, Store, Subscription

# Legacy reply-button strings kept for backward compatibility with old chats & filters
CATALOG = "📚 Каналы"
MY_SUBSCRIPTIONS = "👤 Мои подписки"
HELP = "❓ Помощь"
MENU_TEXTS = frozenset({CATALOG, MY_SUBSCRIPTIONS, HELP})


@dataclass(frozen=True, slots=True)
class ScreenView:
    text: str
    media_type: str | None = None
    media_file_id: str | None = None
    markup: InlineKeyboardMarkup | None = None


def resolve_screen(
    store: Store, screen_key: str, lang: str, **placeholders: Any
) -> tuple[str, str | None, str | None]:
    """Resolve customized screen HTML text and media for a language with clean fallback."""
    cfg = store.screen(screen_key, lang)
    dlang = store.default_lang()
    dcfg = store.screen(screen_key, dlang) if dlang != lang else cfg

    template = (cfg.text if cfg and cfg.text else None) or default_screen_text(lang, screen_key)
    text = safe_format(template, **placeholders) if placeholders else template

    media_type = media_file_id = None
    if cfg and cfg.media_type and cfg.media_file_id:
        media_type, media_file_id = cfg.media_type, cfg.media_file_id
    elif dcfg and dcfg.media_type and dcfg.media_file_id:
        media_type, media_file_id = dcfg.media_type, dcfg.media_file_id

    return text, media_type, media_file_id


def resolve_button(
    store: Store, button_key: str, lang: str, **placeholders: Any
) -> tuple[str, str | None, str | None]:
    """Resolve localized button label, TgAndroidIcons/custom emoji id, and Bot API 9.4 style."""
    cfg = store.button(button_key, lang)
    dlang = store.default_lang()
    dcfg = store.button(button_key, dlang) if dlang != lang else cfg

    template = (cfg.text if cfg and cfg.text else None) or default_button_text(lang, button_key)
    text = safe_format(template, **placeholders) if placeholders else template

    # Explicit "" means owner intentionally cleared the icon; None inherits default TgAndroidIcons icon.
    if cfg is not None and cfg.emoji_id is not None:
        emoji_id = cfg.emoji_id or None
    elif dcfg is not None and dcfg.emoji_id is not None:
        emoji_id = dcfg.emoji_id or None
    else:
        default_icon = ic.DEFAULT_BUTTON_ICONS.get(button_key)
        emoji_id = default_icon.id if default_icon else None

    if cfg is not None and cfg.style is not None:
        style = cfg.style or None
    elif dcfg is not None and dcfg.style is not None:
        style = dcfg.style or None
    else:
        style = DEFAULT_BUTTON_STYLES.get(button_key)

    return text, emoji_id, style


def sys_button(
    store: Store,
    button_key: str,
    lang: str,
    *,
    callback_data: str | None = None,
    url: str | None = None,
    copy_text: str | None = None,
    switch_inline_query: str | None = None,
    text_override: str | None = None,
    **placeholders: Any,
) -> InlineKeyboardButton:
    text, emoji_id, style = resolve_button(store, button_key, lang, **placeholders)
    return make_button(
        text_override if text_override is not None else text,
        callback_data=callback_data,
        url=url,
        copy_text=copy_text,
        switch_inline_query=switch_inline_query,
        emoji_id=emoji_id,
        style=style,
    )


def _append_screen_links(
    rows: list[list[InlineKeyboardButton]], store: Store, screen_key: str, lang: str
) -> None:
    links = store.screen_links(screen_key, lang)
    if not links:
        dlang = store.default_lang()
        if dlang != lang:
            links = store.screen_links(screen_key, dlang)
    for link in links:
        rows.append(
            [
                make_button(
                    link.text,
                    url=link.url,
                    emoji_id=link.emoji_id or ic.LINK.id,
                    style=link.style,
                )
            ]
        )


def promo_description(promo: PromoCode, lang: str) -> str:
    if promo.kind == "percent":
        return tr(lang, "promo_percent_desc", value=promo.value)
    if promo.kind == "stars":
        return tr(lang, "promo_stars_desc", value=promo.value)
    return tr(lang, "promo_trial_desc", value=promo.value)


# ------------------------------------------------------------------
# Screen View Builders
# ------------------------------------------------------------------


def build_home_view(
    store: Store, lang: str, first_name: str = "", *, active_subs_count: int = 0
) -> ScreenView:
    safe_name = html.escape((first_name or "").strip())
    if safe_name:
        greeting_name = f"، \u2068{safe_name}\u2069" if lang == "ar" else f", {safe_name}"
    else:
        greeting_name = ""
    text, mtype, mfid = resolve_screen(
        store, "home", lang, first_name=safe_name, greeting_name=greeting_name
    )

    subs_text, subs_emoji, subs_style = resolve_button(store, "nav_subscriptions", lang)
    if active_subs_count > 0:
        subs_text = f"{subs_text} · {active_subs_count}"

    rows: list[list[InlineKeyboardButton]] = [
        [sys_button(store, "nav_catalog", lang, callback_data="ui:catalog")],
        [make_button(subs_text, callback_data="ui:subs", emoji_id=subs_emoji, style=subs_style)],
    ]
    mid_row: list[InlineKeyboardButton] = [
        sys_button(store, "nav_promo", lang, callback_data="ui:promo")
    ]
    if store.get_bool_setting("ref_enabled", True):
        mid_row.append(sys_button(store, "nav_referral", lang, callback_data="ui:ref"))
    rows.append(mid_row)
    rows.append(
        [
            sys_button(store, "nav_help", lang, callback_data="ui:help"),
            sys_button(store, "nav_language", lang, callback_data="ui:lang"),
        ]
    )
    _append_screen_links(rows, store, "home", lang)
    return ScreenView(text, mtype, mfid, InlineKeyboardMarkup(inline_keyboard=rows))


def build_catalog_view(
    store: Store,
    lang: str,
    *,
    user_id: int | None = None,
    active_promo: PromoCode | None = None,
) -> ScreenView:
    bundles = [b for b in store.bundles() if b.prices and b.channel_ids]
    channels = [c for c in store.channels() if c.prices]
    total = len(bundles) + len(channels)
    screen_key = "catalog" if total else "catalog_empty"
    text, mtype, mfid = resolve_screen(store, screen_key, lang, count=total)

    if total and active_promo and active_promo.kind in {"percent", "stars"}:
        text += tr(
            lang,
            "catalog_promo_note",
            code=html.escape(active_promo.code),
            desc=promo_description(active_promo, lang),
        )

    owned_cids: set[int] = set()
    if user_id is not None:
        owned_cids = {s.chat_id for s in store.subscriptions(user_id)}

    rows: list[list[InlineKeyboardButton]] = []
    for bundle in bundles:
        b_title, _, _, _ = store.resolve_bundle_view(bundle, lang)
        min_stars = min(bundle.prices.values())
        price_hint = tr(lang, "from_price", stars=min_stars)
        label = f"{b_title} ({len(bundle.channel_ids)}) · {price_hint}"
        rows.append(
            [
                make_button(
                    label,
                    callback_data=f"ui:bundle:{bundle.id}",
                    emoji_id=bundle.icon_emoji_id or ic.DEFAULT_BUNDLE_ICON.id,
                    style=bundle.button_style or "primary",
                )
            ]
        )
    for channel in channels:
        c_title, _, _, _ = store.resolve_channel_view(channel, lang)
        min_stars = min(channel.prices.values())
        price_hint = tr(lang, "from_price", stars=min_stars)
        owned_prefix = "✓ " if channel.chat_id in owned_cids else ""
        label = f"{owned_prefix}{c_title} · {price_hint}"
        rows.append(
            [
                make_button(
                    label,
                    callback_data=f"ui:channel:{channel.chat_id}",
                    emoji_id=channel.icon_emoji_id or ic.DEFAULT_CHANNEL_ICON.id,
                    style=channel.button_style,
                )
            ]
        )
    _append_screen_links(rows, store, screen_key, lang)
    rows.append([sys_button(store, "back_home", lang, callback_data="ui:home")])
    return ScreenView(text, mtype, mfid, InlineKeyboardMarkup(inline_keyboard=rows))


def build_channel_view(
    store: Store,
    channel: Channel,
    lang: str,
    active_promo: PromoCode | None = None,
    *,
    current_sub: Subscription | None = None,
) -> ScreenView:
    title, description, ch_mtype, ch_mfid = store.resolve_channel_view(channel, lang)
    promo_applicable = bool(
        active_promo
        and active_promo.kind in {"percent", "stars"}
        and (
            active_promo.target_type is None
            or (
                active_promo.target_type == "channel"
                and (active_promo.target_id is None or active_promo.target_id == channel.chat_id)
            )
        )
    )
    promo_info = ""
    if promo_applicable and active_promo:
        promo_info = "\n" + tr(
            lang,
            "promo_active_line",
            code=html.escape(active_promo.code),
            desc=promo_description(active_promo, lang),
        )
    elif active_promo and active_promo.kind in {"percent", "stars"}:
        promo_info = f"\n{tr(lang, 'promo_wrong_target')}\n"

    status_block = ""
    if current_sub is not None and current_sub.expires_at > int(time.time()):
        status_block = tr(
            lang, "active_sub_banner", date=format_date(current_sub.expires_at, lang)
        )

    text, scr_mtype, scr_mfid = resolve_screen(
        store,
        "channel_card",
        lang,
        title=html.escape(title),
        description=description,
        status_block=status_block,
        promo_info=promo_info,
    )
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")

    mtype = ch_mtype or scr_mtype
    mfid = ch_mfid or scr_mfid

    rows: list[list[InlineKeyboardButton]] = []
    for days, stars in sorted(channel.prices.items()):
        if promo_applicable and active_promo:
            final_stars, discount = store.apply_discount(stars, active_promo)
            if discount > 0:
                btn = sys_button(
                    store,
                    "buy_tariff_discount",
                    lang,
                    callback_data=f"buy:ch:{channel.chat_id}:{days}",
                    days=days,
                    stars=final_stars,
                    old_stars=stars,
                    discount=discount,
                )
            else:
                btn = sys_button(
                    store,
                    "buy_tariff",
                    lang,
                    callback_data=f"buy:ch:{channel.chat_id}:{days}",
                    days=days,
                    stars=stars,
                )
        else:
            btn = sys_button(
                store,
                "buy_tariff",
                lang,
                callback_data=f"buy:ch:{channel.chat_id}:{days}",
                days=days,
                stars=stars,
            )
        rows.append([btn])

    if active_promo:
        rows.append(
            [sys_button(store, "remove_promo", lang, callback_data=f"ui:promo:clear:ch:{channel.chat_id}")]
        )
    else:
        rows.append(
            [sys_button(store, "apply_promo", lang, callback_data=f"ui:promo:ch:{channel.chat_id}")]
        )

    _append_screen_links(rows, store, "channel_card", lang)
    rows.append(
        [
            sys_button(store, "back_catalog", lang, callback_data="ui:catalog"),
            sys_button(store, "back_home", lang, callback_data="ui:home"),
        ]
    )
    return ScreenView(text, mtype, mfid, InlineKeyboardMarkup(inline_keyboard=rows))


def build_bundle_view(
    store: Store, bundle: Bundle, lang: str, active_promo: PromoCode | None = None
) -> ScreenView:
    title, description, bd_mtype, bd_mfid = store.resolve_bundle_view(bundle, lang)
    ch_lines: list[str] = []
    for cid in bundle.channel_ids:
        ch = store.channel(cid)
        if ch:
            ctitle, _, _, _ = store.resolve_channel_view(ch, lang)
            ch_lines.append(f"• {html.escape(ctitle)}")
    channels_text = "\n".join(ch_lines) or "—"

    promo_applicable = bool(
        active_promo
        and active_promo.kind in {"percent", "stars"}
        and (
            active_promo.target_type is None
            or (
                active_promo.target_type == "bundle"
                and (active_promo.target_id is None or active_promo.target_id == bundle.id)
            )
        )
    )
    promo_info = ""
    if promo_applicable and active_promo:
        promo_info = "\n" + tr(
            lang,
            "promo_active_line",
            code=html.escape(active_promo.code),
            desc=promo_description(active_promo, lang),
        )
    elif active_promo and active_promo.kind in {"percent", "stars"}:
        promo_info = f"\n{tr(lang, 'promo_wrong_target')}\n"

    text, scr_mtype, scr_mfid = resolve_screen(
        store,
        "bundle_card",
        lang,
        title=html.escape(title),
        description=description,
        channels=channels_text,
        promo_info=promo_info,
    )
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")

    mtype = bd_mtype or scr_mtype
    mfid = bd_mfid or scr_mfid

    rows: list[list[InlineKeyboardButton]] = []
    for days, stars in sorted(bundle.prices.items()):
        if promo_applicable and active_promo:
            final_stars, discount = store.apply_discount(stars, active_promo)
            if discount > 0:
                btn = sys_button(
                    store,
                    "buy_tariff_discount",
                    lang,
                    callback_data=f"buy:bd:{bundle.id}:{days}",
                    days=days,
                    stars=final_stars,
                    old_stars=stars,
                    discount=discount,
                )
            else:
                btn = sys_button(
                    store,
                    "buy_tariff",
                    lang,
                    callback_data=f"buy:bd:{bundle.id}:{days}",
                    days=days,
                    stars=stars,
                )
        else:
            btn = sys_button(
                store,
                "buy_tariff",
                lang,
                callback_data=f"buy:bd:{bundle.id}:{days}",
                days=days,
                stars=stars,
            )
        rows.append([btn])

    if active_promo:
        rows.append(
            [sys_button(store, "remove_promo", lang, callback_data=f"ui:promo:clear:bd:{bundle.id}")]
        )
    else:
        rows.append(
            [sys_button(store, "apply_promo", lang, callback_data=f"ui:promo:bd:{bundle.id}")]
        )

    _append_screen_links(rows, store, "bundle_card", lang)
    rows.append(
        [
            sys_button(store, "back_catalog", lang, callback_data="ui:catalog"),
            sys_button(store, "back_home", lang, callback_data="ui:home"),
        ]
    )
    return ScreenView(text, mtype, mfid, InlineKeyboardMarkup(inline_keyboard=rows))


def build_subscriptions_view(
    store: Store, subs: list[Subscription], lang: str
) -> ScreenView:
    if not subs:
        text, mtype, mfid = resolve_screen(store, "subscriptions_empty", lang)
        rows: list[list[InlineKeyboardButton]] = [
            [sys_button(store, "nav_catalog", lang, callback_data="ui:catalog")],
        ]
        _append_screen_links(rows, store, "subscriptions_empty", lang)
        rows.append([sys_button(store, "back_home", lang, callback_data="ui:home")])
        return ScreenView(text, mtype, mfid, InlineKeyboardMarkup(inline_keyboard=rows))

    now = int(time.time())
    channels = {c.chat_id: c for c in store.channels(include_hidden=True)}
    lines: list[str] = []
    rows = []
    for sub in subs:
        ch = channels.get(sub.chat_id)
        if ch:
            title, _, _, _ = store.resolve_channel_view(ch, lang)
        else:
            title = str(sub.chat_id)
        date_str = format_date(sub.expires_at, lang)
        days_left = max(1, (sub.expires_at - now + 86399) // 86400)
        rem_str = tr(lang, "days_left_short", days=days_left)
        lines.append(f"• <b>{html.escape(title)}</b>\n  {tr(lang, 'until', date=date_str)} ({rem_str})")

        row_btns = [
            sys_button(
                store,
                "get_link",
                lang,
                callback_data=f"access:{sub.chat_id}",
                title=title,
            )
        ]
        if ch and ch.enabled and ch.prices:
            row_btns.append(
                sys_button(store, "renew", lang, callback_data=f"ui:channel:{sub.chat_id}")
            )
        rows.append(row_btns)

    text, mtype, mfid = resolve_screen(store, "subscriptions", lang, list="\n".join(lines))
    _append_screen_links(rows, store, "subscriptions", lang)
    rows.append([sys_button(store, "back_home", lang, callback_data="ui:home")])
    return ScreenView(text, mtype, mfid, InlineKeyboardMarkup(inline_keyboard=rows))


def build_help_view(store: Store, lang: str) -> ScreenView:
    text, mtype, mfid = resolve_screen(store, "help", lang)
    rows: list[list[InlineKeyboardButton]] = []
    _append_screen_links(rows, store, "help", lang)
    rows.append([sys_button(store, "back_home", lang, callback_data="ui:home")])
    return ScreenView(text, mtype, mfid, InlineKeyboardMarkup(inline_keyboard=rows))


def build_referral_view(store: Store, user_id: int, bot_username: str, lang: str) -> ScreenView:
    link = f"https://t.me/{bot_username}?start=ref_{user_id}"
    stats = store.referral_stats(user_id)
    reward_days = store.get_int_setting("ref_reward_days", 7)
    discount_pct = store.get_int_setting("ref_discount_percent", 10)
    reward_parts: list[str] = []
    if reward_days > 0:
        reward_parts.append(tr(lang, "ref_reward_days_text", days=reward_days))
    if discount_pct > 0:
        reward_parts.append(tr(lang, "ref_reward_discount_text", percent=discount_pct))
    reward_text = "\n".join(reward_parts)

    text, mtype, mfid = resolve_screen(
        store,
        "referral",
        lang,
        link=link,
        invited=stats["invited"],
        buyers=stats["buyers"],
        earned_days=stats["earned_days"],
        reward_text=reward_text,
    )
    share_url = (
        f"https://t.me/share/url?url={urllib.parse.quote(link)}"
        f"&text={urllib.parse.quote(tr(lang, 'share_text'))}"
    )
    rows: list[list[InlineKeyboardButton]] = [
        [
            sys_button(store, "copy_ref", lang, copy_text=link),
            sys_button(store, "share_ref", lang, url=share_url),
        ]
    ]
    _append_screen_links(rows, store, "referral", lang)
    rows.append([sys_button(store, "back_home", lang, callback_data="ui:home")])
    return ScreenView(text, mtype, mfid, InlineKeyboardMarkup(inline_keyboard=rows))


def build_promo_view(
    store: Store, user_id: int, lang: str, *, back_callback: str = "ui:home"
) -> ScreenView:
    profile = store.user(user_id)
    active_line = ""
    has_active = False
    if profile and profile.active_promo:
        p, err = store.validate_promo(profile.active_promo, user_id)
        if p and not err:
            has_active = True
            active_line = tr(
                lang, "promo_active_line", code=html.escape(p.code), desc=promo_description(p, lang)
            )
    text, mtype, mfid = resolve_screen(store, "promo", lang, active_promo=active_line)
    rows: list[list[InlineKeyboardButton]] = []
    if has_active:
        rows.append([sys_button(store, "remove_promo", lang, callback_data="ui:promo:clear:promo:0")])
    _append_screen_links(rows, store, "promo", lang)
    back_key = "back_catalog" if back_callback != "ui:home" else "back_home"
    rows.append([sys_button(store, back_key, lang, callback_data=back_callback)])
    return ScreenView(text, mtype, mfid, InlineKeyboardMarkup(inline_keyboard=rows))


def build_language_view(store: Store, lang: str) -> ScreenView:
    text, mtype, mfid = resolve_screen(
        store, "language", lang, current_lang=LANGUAGE_NAMES.get(lang, lang)
    )
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for code in LANGUAGES:
        row.append(
            make_button(
                LANGUAGE_NAMES[code],
                callback_data=f"ui:setlang:{code}",
                icon=ic.CHECK if code == lang else None,
                style="primary" if code == lang else None,
            )
        )
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    _append_screen_links(rows, store, "language", lang)
    rows.append([sys_button(store, "back_home", lang, callback_data="ui:home")])
    return ScreenView(text, mtype, mfid, InlineKeyboardMarkup(inline_keyboard=rows))


def build_screen_preview(store: Store, screen_key: str, lang: str) -> ScreenView:
    """Build a realistic live preview of any customizable screen for the admin panel."""
    sample_vars: dict[str, Any] = {
        "first_name": "Alex",
        "greeting_name": "، \u2068Alex\u2069" if lang == "ar" else ", Alex",
        "count": 3,
        "title": "VIP Crypto Signals",
        "description": "Пример описания закрытого канала.",
        "channels": "• Channel #1\n• Channel #2",
        "status_block": "",
        "promo_info": "",
        "list": "• <b>VIP Crypto Signals</b>\n  до 31.12.2026 23:59 UTC (ост. 14 дн.)",
        "link": "https://t.me/your_bot?start=ref_12345",
        "invited": 12,
        "buyers": 4,
        "earned_days": 28,
        "reward_text": tr(lang, "ref_reward_days_text", days=7),
        "active_promo": "",
        "current_lang": LANGUAGE_NAMES.get(lang, lang),
        "expires_at": "31.12.2026 23:59 UTC",
        "links": "• VIP Crypto Signals: https://t.me/+example",
        "days": 30,
        "stars": 150,
        "days_left": 1,
        "promo_note": tr(lang, "nudge_promo_note", percent=10, code="BACK10", hours=48),
    }
    if screen_key == "home":
        view = build_home_view(store, lang, "Alex", active_subs_count=2)
        rows = list(view.markup.inline_keyboard) if view.markup else []
        rows.append([make_button("Закрыть превью", icon=ic.BACK, callback_data=f"adm:scr:{screen_key}:{lang}")])
        return ScreenView(view.text, view.media_type, view.media_file_id, InlineKeyboardMarkup(inline_keyboard=rows))

    text, mtype, mfid = resolve_screen(store, screen_key, lang, **sample_vars)
    rows = []
    if screen_key in {"catalog", "catalog_empty"}:
        rows.append(
            [
                make_button(
                    "VIP Signals · от 50 ⭐",
                    icon=ic.DEFAULT_CHANNEL_ICON,
                    callback_data="adm:noop",
                    style="primary",
                )
            ]
        )
    elif screen_key in {"channel_card", "bundle_card"}:
        rows.append([sys_button(store, "buy_tariff", lang, callback_data="adm:noop", days=30, stars=150)])
        rows.append([sys_button(store, "apply_promo", lang, callback_data="adm:noop")])
    elif screen_key == "subscriptions":
        rows.append(
            [
                sys_button(store, "get_link", lang, callback_data="adm:noop", title="VIP Channel"),
                sys_button(store, "renew", lang, callback_data="adm:noop"),
            ]
        )
    elif screen_key in {"access_link", "payment_success"}:
        rows.append([sys_button(store, "join_channel", lang, url="https://t.me/telegram")])
    elif screen_key in {"reminder", "expired_notice", "nudge_winback"}:
        rows.append([sys_button(store, "renew", lang, callback_data="adm:noop")])
    elif screen_key == "nudge_checkout":
        rows.append([make_button(tr(lang, "nudge_cta_checkout"), icon=ic.STAR_SPARKLE, callback_data="adm:noop", style="success")])
    _append_screen_links(rows, store, screen_key, lang)
    rows.append([make_button("Закрыть превью", icon=ic.BACK, callback_data=f"adm:scr:{screen_key}:{lang}")])
    return ScreenView(text, mtype, mfid, InlineKeyboardMarkup(inline_keyboard=rows))
