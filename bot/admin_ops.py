"""Owner operations: extensive stats, CSV export, subscribers, refunds, promos, referrals, broadcasts, settings."""
from __future__ import annotations

import asyncio
import html
import secrets
import time
from contextlib import suppress
from typing import Any

from aiogram import Bot, F, Router
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.filters import BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from . import icons as ic
from .access import Access
from .analytics import (
    PERIOD_LABELS,
    PERIODS,
    export_payments_csv,
    export_users_csv,
    render_funnel,
    render_languages,
    render_overview,
    render_products,
    render_promo_stats,
    render_utm_and_referrals,
)
from .automation import Automation
from .i18n import DEFAULT_LANG, LANGUAGE_NAMES, LANGUAGES, format_date, tr
from .owners import OwnerSpec, normalize_owner_ids
from .rich import (
    extract_button_label_and_emoji,
    extract_html,
    extract_media,
    make_button,
    plain_alert,
    render_screen_message,
    send_rich_message,
    strip_tg_emoji_tags,
)
from .store import Store
from .translator import active_translator_name


class OpsState(StatesGroup):
    USER_SEARCH = State()
    GRANT_DAYS = State()
    PROMO_CODE = State()
    PROMO_VALUE = State()
    PROMO_LIMIT = State()
    PROMO_EXPIRE = State()
    REF_DAYS = State()
    REF_DISCOUNT = State()
    BC_CONTENT = State()
    BC_BTN_TEXT = State()
    BC_BTN_URL = State()
    CFG_RATE = State()


_SETTING_DEFAULTS: dict[str, bool] = {
    "notify_purchase": True,
    "notify_new_user": False,
    "notify_refund": True,
    "notify_expired_user": True,
}
_VALID_STATS_TABS: frozenset[str] = frozenset({"ov", "fn", "pr", "lg", "ut", "pm", "rc"})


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
    try:
        await query.answer(text, show_alert=alert)
    except TelegramAPIError:
        pass


def _cancel_markup(back_cb: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[make_button("Отмена", icon=ic.CLOSE_CIRCLE, callback_data=back_cb, style="danger")]]
    )


async def sync_localized_commands(bot: Bot, default_lang: str = DEFAULT_LANG) -> None:
    """Register Telegram slash commands for all supported languages + default."""
    base_lang = default_lang if default_lang in LANGUAGES else DEFAULT_LANG
    for lang in LANGUAGES:
        cmds = [
            BotCommand(command="start", description=tr(lang, "cmd_start")),
            BotCommand(command="catalog", description=tr(lang, "cmd_catalog")),
            BotCommand(command="subs", description=tr(lang, "cmd_subs")),
            BotCommand(command="lang", description=tr(lang, "cmd_lang")),
            BotCommand(command="help", description=tr(lang, "cmd_help")),
            BotCommand(command="cancel", description=tr(lang, "cmd_cancel")),
        ]
        with suppress(TelegramAPIError):
            await bot.set_my_commands(cmds, language_code=lang)
    with suppress(TelegramAPIError):
        await bot.set_my_commands(
            [
                BotCommand(command="start", description=tr(base_lang, "cmd_start")),
                BotCommand(command="catalog", description=tr(base_lang, "cmd_catalog")),
                BotCommand(command="subs", description=tr(base_lang, "cmd_subs")),
                BotCommand(command="lang", description=tr(base_lang, "cmd_lang")),
                BotCommand(command="help", description=tr(base_lang, "cmd_help")),
                BotCommand(command="cancel", description=tr(base_lang, "cmd_cancel")),
            ]
        )


def _stats_keyboard(tab: str, period: str) -> InlineKeyboardMarkup:
    period_row = [
        make_button(
            PERIOD_LABELS[p],
            icon=ic.CHECK if p == period else None,
            callback_data=f"adm:st:{tab}:{p}",
            style="primary" if p == period else None,
        )
        for p in PERIODS
    ]
    tabs_1 = [
        make_button("Обзор", icon=ic.BAR_CHART, callback_data=f"adm:st:ov:{period}", style="primary" if tab == "ov" else None),
        make_button("Воронка", icon=ic.LINE_CHART, callback_data=f"adm:st:fn:{period}", style="primary" if tab == "fn" else None),
        make_button("Каналы", icon=ic.CHANNEL, callback_data=f"adm:st:pr:{period}", style="primary" if tab == "pr" else None),
    ]
    tabs_2 = [
        make_button("Языки", icon=ic.GLOBE, callback_data=f"adm:st:lg:{period}", style="primary" if tab == "lg" else None),
        make_button("UTM/Реф", icon=ic.NETWORK, callback_data=f"adm:st:ut:{period}", style="primary" if tab == "ut" else None),
        make_button("Промо", icon=ic.TAG, callback_data=f"adm:st:pm:{period}", style="primary" if tab == "pm" else None),
    ]
    tabs_3 = [
        make_button(
            "Последние платежи",
            icon=ic.RECEIPT,
            callback_data=f"adm:st:rc:{period}",
            style="primary" if tab == "rc" else None,
        ),
    ]
    csv_row = [
        make_button("CSV · Платежи", icon=ic.DOWNLOAD, callback_data="adm:stcsv:pay"),
        make_button("CSV · Юзеры", icon=ic.DOWNLOAD, callback_data="adm:stcsv:usr"),
    ]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            period_row,
            tabs_1,
            tabs_2,
            tabs_3,
            csv_row,
            [make_button("В панель", icon=ic.BACK, callback_data="adm:menu")],
        ]
    )


def _render_recent_payments(store: Store) -> str:
    items = store.recent_payments(limit=12)
    channels = {c.chat_id: c for c in store.channels(include_hidden=True)}
    bundles = {b.id: b for b in store.bundles(include_hidden=True)}
    if not items:
        return f"{ic.RECEIPT} <b>Последние платежи</b>\n\n<blockquote>Платежей пока нет.</blockquote>"
    body: list[str] = []
    for p in items:
        u = store.user(p.user_id)
        who = f"@{u.username}" if u and u.username else str(p.user_id)
        if p.bundle_id:
            target = f"VIP · {bundles[p.bundle_id].title}" if p.bundle_id in bundles else f"VIP #{p.bundle_id}"
        else:
            target = channels[p.chat_id].title if p.chat_id in channels else str(p.chat_id)
        ref_mark = " (ВОЗВРАТ)" if p.refunded_at else ""
        body.append(
            f"• {format_date(p.paid_at, 'ru')} · {html.escape(who)} · <b>{html.escape(target)}</b> "
            f"({p.days}д) — <b>{p.stars} ⭐</b>{ref_mark}"
        )
    return f"{ic.RECEIPT} <b>Последние 12 платежей</b>\n\n<blockquote>" + "\n".join(body) + "</blockquote>"


def _render_stats_tab(store: Store, tab: str, period: str) -> str:
    if tab == "fn":
        return render_funnel(store, period)
    if tab == "pr":
        return render_products(store, period)
    if tab == "lg":
        return render_languages(store, period)
    if tab == "ut":
        return render_utm_and_referrals(store, period)
    if tab == "pm":
        return render_promo_stats(store, period)
    if tab == "rc":
        return _render_recent_payments(store)
    return render_overview(store, period)


def _user_profile_view(store: Store, user_id: int, *, notice: str = "") -> tuple[str, InlineKeyboardMarkup]:
    profile = store.user(user_id)
    subs = store.subscriptions(user_id)
    payments = store.user_payments(user_id, limit=10)
    channels = {c.chat_id: c for c in store.channels(include_hidden=True)}
    total_stars = sum(p.stars for p in payments if not p.refunded_at)
    uname = f"@{profile.username}" if profile and profile.username else "—"
    fname = html.escape(profile.first_name or "—") if profile else "—"
    lang_label = LANGUAGE_NAMES.get(profile.lang, profile.lang) if profile else "—"
    utm = html.escape(profile.utm_source or "—") if profile else "—"
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""

    info_lines = [
        f"Имя: {fname} · {uname}",
        f"Язык: {lang_label} · UTM: <code>{utm}</code>",
        f"Платежей: <b>{len(payments)}</b> ({total_stars} ⭐)",
    ]
    if profile and profile.referrer_id:
        info_lines.append(f"Реферер: <code>{profile.referrer_id}</code>")

    sub_lines: list[str] = []
    rows: list[list[InlineKeyboardButton]] = []
    if not subs:
        sub_lines.append("• Нет активных подписок")
    else:
        for s in subs:
            ctitle = channels[s.chat_id].title if s.chat_id in channels else str(s.chat_id)
            sub_lines.append(f"• <b>{html.escape(ctitle)}</b> — до {format_date(s.expires_at, 'ru')} ({s.source})")
            rows.append(
                [
                    make_button(
                        f"Снять · {ctitle[:26]}",
                        icon=ic.USER_BAN,
                        callback_data=f"adm:usr:rev:{user_id}:{s.chat_id}",
                        style="danger",
                    )
                ]
            )

    text = (
        f"{header_notice}"
        f"{ic.USER_CIRCLE} <b>Пользователь</b> <code>{user_id}</code>\n"
        f"<blockquote>" + "\n".join(info_lines) + "</blockquote>\n\n"
        f"{ic.KEY} <b>Активные подписки:</b>\n"
        f"<blockquote>" + "\n".join(sub_lines) + "</blockquote>"
    )

    rows.append(
        [make_button("Выдать / продлить доступ", icon=ic.PLUS_CIRCLE, callback_data=f"adm:usr:grant:{user_id}", style="success")]
    )
    refundable = [p for p in payments if not p.refunded_at and p.stars > 0 and not p.telegram_charge_id.startswith("promo:")]
    if refundable:
        rows.append(
            [
                make_button(
                    f"Возврат Stars ({len(refundable)})",
                    icon=ic.REFUND,
                    callback_data=f"adm:usr:reflist:{user_id}",
                    style="danger",
                )
            ]
        )
    rows.append([make_button("К подписчикам", icon=ic.BACK, callback_data="adm:usr:menu")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def _promos_list_view(store: Store) -> tuple[str, InlineKeyboardMarkup]:
    items = store.promos(include_system=False)
    sys_cnt = store.system_promos_count()
    sys_note = f"\n<i>Автоматических реферальных кодов: {sys_cnt}</i>" if sys_cnt else ""
    text = f"{ic.TAG} <b>Промокоды ({len(items)})</b>\n\n" + (
        "Выберите промокод для управления или создайте новый:" if items else "<blockquote>Промокодов пока нет.</blockquote>"
    ) + sys_note
    rows: list[list[InlineKeyboardButton]] = []
    for p in items[:20]:
        kind_str = {"percent": f"-{p.value}%", "stars": f"-{p.value} ⭐", "trial": f"+{p.value}д"}.get(p.kind, "")
        uses = f"{p.used_count}/{p.max_uses}" if p.max_uses else str(p.used_count)
        rows.append(
            [
                make_button(
                    f"{p.code} · {kind_str} [{uses}]",
                    icon=ic.OK_CIRCLE if p.enabled else ic.CLOSE_CIRCLE,
                    callback_data=f"adm:prm:view:{p.code}",
                )
            ]
        )
    rows.append([make_button("Создать промокод", icon=ic.PLUS_CIRCLE, callback_data="adm:prm:new", style="success")])
    rows.append([make_button("В панель", icon=ic.BACK, callback_data="adm:menu")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def _promo_detail_view(store: Store, code: str, *, notice: str = "") -> tuple[str, InlineKeyboardMarkup]:
    p = store.promo(code)
    if p is None:
        return "Промокод не найден.", InlineKeyboardMarkup(
            inline_keyboard=[[make_button("К промокодам", icon=ic.BACK, callback_data="adm:prm:list")]]
        )
    kind_str = {
        "percent": f"Скидка {p.value}%",
        "stars": f"Скидка {p.value} ⭐",
        "trial": f"Пробный доступ {p.value} дн.",
    }.get(p.kind, p.kind)
    lim = str(p.max_uses) if p.max_uses else "безлимит"
    exp = format_date(p.expires_at, "ru") if p.expires_at else "бессрочный"
    if p.target_type == "channel" and p.target_id:
        ch = store.channel(p.target_id)
        tgt = f"канал «{html.escape(ch.title) if ch else p.target_id}»"
    elif p.target_type == "bundle" and p.target_id:
        bd = store.bundle(p.target_id)
        tgt = f"VIP «{html.escape(bd.title) if bd else p.target_id}»"
    else:
        tgt = "все каналы и пакеты"
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""
    text = (
        f"{header_notice}"
        f"{ic.TAG} <b>Промокод <code>{html.escape(p.code)}</code></b>\n\n"
        f"<blockquote>"
        f"Статус: <b>{'активен' if p.enabled else 'выключен'}</b>\n"
        f"Тип: <b>{kind_str}</b>\n"
        f"Использований: <b>{p.used_count} / {lim}</b>\n"
        f"Действует до: <b>{exp}</b>\n"
        f"Область: <b>{tgt}</b>"
        f"</blockquote>"
    )
    rows = [
        [
            make_button(
                "Выключить" if p.enabled else "Включить",
                icon=ic.EYE_OFF if p.enabled else ic.EYE,
                callback_data=f"adm:prm:tog:{p.code}",
                style=None if p.enabled else "success",
            ),
            make_button("Удалить", icon=ic.TRASH, callback_data=f"adm:prm:del:{p.code}", style="danger"),
        ],
        [make_button("К промокодам", icon=ic.BACK, callback_data="adm:prm:list")],
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def _ref_settings_view(store: Store, *, notice: str = "") -> tuple[str, InlineKeyboardMarkup]:
    enabled = store.get_bool_setting("ref_enabled", True)
    days = store.get_int_setting("ref_reward_days", 7)
    disc = store.get_int_setting("ref_discount_percent", 10)
    target_cid = store.get_int_setting("ref_target_channel_id", 0)
    ch = store.channel(target_cid) if target_cid else None
    ch_label = html.escape(ch.title) if ch else "авто (продлить активную или выдать промокод)"
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""

    text = (
        f"{header_notice}"
        f"{ic.USER_PLUS} <b>Реферальная программа</b>\n\n"
        f"<blockquote>"
        f"Статус: <b>{'включена' if enabled else 'отключена'}</b>\n"
        f"Бонус рефереру за первую покупку: <b>+{days} дн.</b>\n"
        f"Скидка приглашённому другу: <b>{disc}%</b>\n"
        f"Целевой канал награды: <b>{ch_label}</b>"
        f"</blockquote>"
    )
    rows = [
        [
            make_button(
                "Выключить" if enabled else "Включить",
                icon=ic.CLOSE_CIRCLE if enabled else ic.OK_CIRCLE,
                callback_data="adm:ref:tog",
                style="danger" if enabled else "success",
            )
        ],
        [
            make_button("Бонусные дни", icon=ic.CALENDAR, callback_data="adm:ref:days"),
            make_button("Скидка другу", icon=ic.TAG, callback_data="adm:ref:disc"),
        ],
        [make_button("Целевой канал награды", icon=ic.CHANNEL, callback_data="adm:ref:ch")],
        [make_button("В панель", icon=ic.BACK, callback_data="adm:menu")],
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def _settings_view(
    store: Store, *, notice: str = "", owner_count: int | None = None
) -> tuple[str, InlineKeyboardMarkup]:
    np = store.get_bool_setting("notify_purchase", _SETTING_DEFAULTS["notify_purchase"])
    nu = store.get_bool_setting("notify_new_user", _SETTING_DEFAULTS["notify_new_user"])
    nr = store.get_bool_setting("notify_refund", _SETTING_DEFAULTS["notify_refund"])
    ne = store.get_bool_setting("notify_expired_user", _SETTING_DEFAULTS["notify_expired_user"])
    dlang = store.default_lang()
    rate = store.get_float_setting("stars_usd_rate", 0.013)
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""
    owners_line = f"\nВладельцев в .env: <b>{owner_count}</b>" if owner_count else ""

    text = (
        f"{header_notice}"
        f"{ic.SETTINGS} <b>Настройки бота и уведомлений</b>\n\n"
        f"<blockquote>"
        f"Язык по умолчанию: <b>{LANGUAGE_NAMES[dlang]}</b>\n"
        f"Курс 1 ⭐ для аналитики: <b>${rate:.4f}</b>\n"
        f"Автоперевод: <b>{active_translator_name()}</b>\n"
        f"Тема иконок: <a href=\"{ic.PACK_URL}\">{ic.PACK_NAME}</a>"
        f"{owners_line}"
        f"</blockquote>"
    )
    half = (len(LANGUAGES) + 1) // 2
    lang_rows = [
        [
            make_button(
                c.upper(),
                icon=ic.CHECK if c == dlang else None,
                callback_data=f"adm:cfg:dlang:{c}",
                style="primary" if c == dlang else None,
            )
            for c in LANGUAGES[:half]
        ],
        [
            make_button(
                c.upper(),
                icon=ic.CHECK if c == dlang else None,
                callback_data=f"adm:cfg:dlang:{c}",
                style="primary" if c == dlang else None,
            )
            for c in LANGUAGES[half:]
        ],
    ]
    rows = [
        [
            make_button(
                "Алерт о покупках",
                icon=ic.BELL if np else ic.BELL_OFF,
                callback_data="adm:cfg:tog:notify_purchase",
                style="success" if np else None,
            ),
            make_button(
                "Алерт о юзерах",
                icon=ic.BELL if nu else ic.BELL_OFF,
                callback_data="adm:cfg:tog:notify_new_user",
                style="success" if nu else None,
            ),
        ],
        [
            make_button(
                "Алерт о возвратах",
                icon=ic.BELL if nr else ic.BELL_OFF,
                callback_data="adm:cfg:tog:notify_refund",
                style="success" if nr else None,
            ),
            make_button(
                "Юзеру об истечении",
                icon=ic.BELL if ne else ic.BELL_OFF,
                callback_data="adm:cfg:tog:notify_expired_user",
                style="success" if ne else None,
            ),
        ],
        *lang_rows,
        [
            make_button("Курс 1 ⭐ ($)", icon=ic.DOLLAR, callback_data="adm:cfg:rate"),
            make_button("Обновить команды", icon=ic.RENEW, callback_data="adm:cfg:cmds"),
        ],
        [make_button("Тест прем-эмодзи", icon=ic.WAND, callback_data="adm:cfg:testemoji", style="primary")],
        [make_button("В панель", icon=ic.BACK, callback_data="adm:menu")],
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def _nudges_view(store: Store, *, notice: str = "") -> tuple[str, InlineKeyboardMarkup]:
    ch_on = store.get_bool_setting("nudge_checkout_enabled", True)
    ch_delay = store.get_int_setting("nudge_checkout_delay_min", 120)
    ch_disc = store.get_int_setting("nudge_checkout_discount", 0)
    wb_on = store.get_bool_setting("nudge_winback_enabled", True)
    wb_days = store.get_int_setting("nudge_winback_days", 3)
    wb_disc = store.get_int_setting("nudge_winback_discount", 10)
    nst = store.nudge_stats(30)
    dlang = store.default_lang()
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""

    ch_delay_str = f"{ch_delay // 60} ч" if ch_delay >= 60 and ch_delay % 60 == 0 else f"{ch_delay} мин"
    text = (
        f"{header_notice}"
        f"{ic.TREND_CIRCLE} <b>Авто-дожимы и возврат (Win-Back)</b>\n\n"
        f"<blockquote>"
        f"<b>1. Брошенная оплата:</b> {'🟢 вкл' if ch_on else '⚪ выкл'}\n"
        f"   Через <b>{ch_delay_str}</b> · бонус-скидка: <b>{f'{ch_disc}%' if ch_disc else 'без скидки'}</b>\n"
        f"<b>2. Истёкшие подписчики:</b> {'🟢 вкл' if wb_on else '⚪ выкл'}\n"
        f"   Через <b>{wb_days} дн.</b> · бонус-скидка: <b>{f'{wb_disc}%' if wb_disc else 'без скидки'}</b>\n"
        f"<b>За 30 дней:</b> оплат: {nst['checkout_sent']} · win-back: {nst['winback_sent']} · вернулось: <b>{nst['converted']}</b>"
        f"</blockquote>\n\n"
        f"<i>Скидка выдаётся личным одноразовым промокодом и автоматически привязывается к аккаунту.</i>"
    )
    rows: list[list[InlineKeyboardButton]] = [
        [
            make_button(
                "Дожим оплаты",
                icon=ic.OK_CIRCLE if ch_on else ic.CLOSE_CIRCLE,
                callback_data="adm:ndg:tog:checkout",
                style="success" if ch_on else None,
            ),
            make_button(
                "Win-Back",
                icon=ic.OK_CIRCLE if wb_on else ic.CLOSE_CIRCLE,
                callback_data="adm:ndg:tog:winback",
                style="success" if wb_on else None,
            ),
        ],
        [
            make_button(
                lbl,
                icon=ic.CHECK if ch_delay == mins else None,
                callback_data=f"adm:ndg:cdelay:{mins}",
                style="primary" if ch_delay == mins else None,
            )
            for mins, lbl in ((30, "Оплата: 30м"), (120, "2ч"), (240, "4ч"))
        ],
        [
            make_button(
                lbl,
                icon=ic.CHECK if ch_disc == pct else None,
                callback_data=f"adm:ndg:cdisc:{pct}",
                style="primary" if ch_disc == pct else None,
            )
            for pct, lbl in ((0, "Скидка: 0%"), (10, "10%"), (15, "15%"), (20, "20%"))
        ],
        [
            make_button(
                lbl,
                icon=ic.CHECK if wb_days == d else None,
                callback_data=f"adm:ndg:wdelay:{d}",
                style="primary" if wb_days == d else None,
            )
            for d, lbl in ((1, "Win-Back: 1д"), (3, "3д"), (7, "7д"))
        ],
        [
            make_button(
                lbl,
                icon=ic.CHECK if wb_disc == pct else None,
                callback_data=f"adm:ndg:wdisc:{pct}",
                style="primary" if wb_disc == pct else None,
            )
            for pct, lbl in ((0, "WB-скидка: 0%"), (10, "10%"), (15, "15%"), (20, "20%"))
        ],
        [
            make_button("Текст дожима", icon=ic.EDIT, callback_data=f"adm:scr:nudge_checkout:{dlang}"),
            make_button("Текст win-back", icon=ic.EDIT, callback_data=f"adm:scr:nudge_winback:{dlang}"),
        ],
        [make_button("В панель", icon=ic.BACK, callback_data="adm:menu")],
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def _backup_view(
    store: Store, *, notice: str = "", owner_count: int = 1
) -> tuple[str, InlineKeyboardMarkup]:
    enabled = store.get_bool_setting("backup_enabled", True)
    interval_h = store.get_int_setting("backup_interval_hours", 24)
    last_at = store.get_int_setting("backup_last_at", 0)
    local_cnt = store.local_backup_count()
    last_str = format_date(last_at, "ru") if last_at > 0 else "ещё не делался"
    interval_label = {12: "каждые 12 ч", 24: "каждые 24 ч", 72: "каждые 3 дн.", 168: "раз в 7 дн."}.get(
        interval_h, f"каждые {interval_h} ч"
    )
    header_notice = f"{ic.VERIFIED} <b>{html.escape(notice)}</b>\n\n" if notice else ""

    text = (
        f"{header_notice}"
        f"{ic.DOWNLOAD} <b>Автобэкап базы данных (SQLite)</b>\n\n"
        f"<blockquote>"
        f"Автобэкап: <b>{'🟢 включён' if enabled else '⚪ выключен'}</b> ({interval_label})\n"
        f"Получатели: <b>все владельцы ({owner_count})</b>\n"
        f"Последний бэкап: <b>{last_str}</b>\n"
        f"Копий на сервере: <b>{local_cnt}</b> (хранятся последние 7)"
        f"</blockquote>\n\n"
        f"<i>Создаётся консистентный онлайн-снимок SQLite (WAL-safe) в формате <code>.sqlite3.gz</code> "
        f"и отправляется файлом прямо в личку владельцам.</i>"
    )
    rows: list[list[InlineKeyboardButton]] = [
        [make_button("Сделать бэкап сейчас", icon=ic.DOWNLOAD, callback_data="adm:bkp:now", style="success")],
    ]
    if owner_count > 1:
        rows.append(
            [
                make_button(
                    f"Отправить всем владельцам ({owner_count})",
                    icon=ic.SEND,
                    callback_data="adm:bkp:all",
                    style="primary",
                )
            ]
        )
    rows.append(
        [
            make_button(
                "Выключить автобэкап" if enabled else "Включить автобэкап",
                icon=ic.CLOSE_CIRCLE if enabled else ic.OK_CIRCLE,
                callback_data="adm:bkp:tog",
                style="danger" if enabled else "success",
            )
        ]
    )
    rows.append(
        [
            make_button(
                lbl,
                icon=ic.CHECK if interval_h == hrs else None,
                callback_data=f"adm:bkp:int:{hrs}",
                style="primary" if interval_h == hrs else None,
            )
            for hrs, lbl in ((12, "12 ч"), (24, "24 ч"), (72, "3 дн."), (168, "7 дн."))
        ]
    )
    rows.append([make_button("В панель", icon=ic.BACK, callback_data="adm:menu")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def build_ops_admin_router(
    owner_id: OwnerSpec,
    store: Store,
    access: Access | None = None,
    automation: Automation | None = None,
) -> Router:
    router = Router(name="admin_ops")
    owners = normalize_owner_ids(owner_id)
    owner_msg = _OwnerMsgFilter(owners)
    background_tasks: set[asyncio.Task[Any]] = set()

    # ------------------------------------------------------------------
    # Extensive Statistics + CSV Export
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "adm:stats")
    async def stats_entry(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners):
            return
        await _safe_ans(query)
        await render_screen_message(query, _render_stats_tab(store, "ov", "30d"), reply_markup=_stats_keyboard("ov", "30d"))

    @router.callback_query(F.data.startswith("adm:st:"))
    async def stats_tab(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            return
        _, _, tab, period = parts
        if tab not in _VALID_STATS_TABS or period not in PERIODS:
            return
        await _safe_ans(query)
        await render_screen_message(query, _render_stats_tab(store, tab, period), reply_markup=_stats_keyboard(tab, period))

    @router.callback_query(F.data.startswith("adm:stcsv:"))
    async def stats_csv(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data or not query.message:
            return
        kind = query.data.rsplit(":", 1)[1]
        await _safe_ans(query, "Формирую CSV…")
        if kind == "pay":
            raw = export_payments_csv(store)
            fname = "payments.csv"
            cap = "Выгрузка всех платежей (CSV)"
        else:
            raw = export_users_csv(store)
            fname = "users.csv"
            cap = "Выгрузка всех пользователей (CSV)"
        await query.message.answer_document(BufferedInputFile(raw, filename=fname), caption=cap)

    # ------------------------------------------------------------------
    # Subscriber Management & Stars Refunds
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "adm:usr:menu")
    async def users_menu(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await state.clear()
        await _safe_ans(query)
        rows = [
            [make_button("Найти по ID или @username", icon=ic.USER_SEARCH, callback_data="adm:usr:search", style="primary")],
            [make_button("Активные подписчики", icon=ic.USER_CHECK, callback_data="adm:usr:list:act:0")],
            [make_button("Последние пользователи", icon=ic.USERS, callback_data="adm:usr:list:all:0")],
            [make_button("В панель", icon=ic.BACK, callback_data="adm:menu")],
        ]
        await render_screen_message(
            query,
            f"{ic.USERS} <b>Управление подписчиками</b>\n\n"
            "<blockquote>Поиск пользователя, ручная выдача/продление/отзыв доступа и возврат Telegram Stars.</blockquote>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data == "adm:usr:search")
    async def user_search_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await _safe_ans(query)
        await state.set_state(OpsState.USER_SEARCH)
        await render_screen_message(
            query,
            f"{ic.USER_SEARCH} Отправьте числовой Telegram ID или <code>@username</code> пользователя.",
            reply_markup=_cancel_markup("adm:usr:menu"),
        )

    @router.message(OpsState.USER_SEARCH, owner_msg, F.text, ~F.text.startswith("/"))
    async def user_search_run(message: Message, state: FSMContext) -> None:
        if not message.text:
            return
        q = message.text.strip()
        profile = store.find_user(q)
        if profile is None and q.removeprefix("-").isdigit():
            uid = int(q)
            await state.clear()
            text, markup = _user_profile_view(store, uid)
            await render_screen_message(message, text, reply_markup=markup)
            return
        if profile is None:
            await message.answer(
                "Пользователь не найден в базе. Попробуйте числовой ID.",
                reply_markup=_cancel_markup("adm:usr:menu"),
            )
            return
        await state.clear()
        text, markup = _user_profile_view(store, profile.user_id)
        await render_screen_message(message, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:usr:list:"))
    async def users_list(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        try:
            _, _, _, mode, raw_page = query.data.split(":", 4)
            page = max(0, int(raw_page))
        except ValueError:
            return
        per_page = 10
        items = store.list_users(limit=per_page + 1, offset=page * per_page, only_active_subs=(mode == "act"))
        has_next = len(items) > per_page
        items = items[:per_page]
        await _safe_ans(query)
        rows: list[list[InlineKeyboardButton]] = []
        for u in items:
            label = f"{'@' + u.username if u.username else (u.first_name or str(u.user_id))} · {u.lang.upper()}"
            rows.append([make_button(label, icon=ic.USER, callback_data=f"adm:usr:view:{u.user_id}")])
        nav: list[InlineKeyboardButton] = []
        if page > 0:
            nav.append(make_button("Назад", icon=ic.BACK, callback_data=f"adm:usr:list:{mode}:{page - 1}"))
        if has_next:
            nav.append(make_button("Далее", icon=ic.SHARE, callback_data=f"adm:usr:list:{mode}:{page + 1}"))
        if nav:
            rows.append(nav)
        rows.append([make_button("К подписчикам", icon=ic.BACK, callback_data="adm:usr:menu")])
        title = "Активные подписчики" if mode == "act" else "Последние пользователи"
        await render_screen_message(
            query,
            f"{ic.USERS} <b>{title}</b> · стр. {page + 1}" + ("\n\n<blockquote>Список пуст.</blockquote>" if not items else ""),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data.startswith("adm:usr:view:"))
    async def user_view(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        await state.clear()
        try:
            uid = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        await _safe_ans(query)
        text, markup = _user_profile_view(store, uid)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:usr:grant:"))
    async def user_grant_pick_target(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        try:
            uid = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        channels = store.channels(include_hidden=True)
        bundles = [b for b in store.bundles(include_hidden=True) if b.channel_ids]
        if not channels and not bundles:
            await _safe_ans(query, "Сначала добавьте хотя бы один канал", alert=True)
            return
        await _safe_ans(query)
        rows: list[list[InlineKeyboardButton]] = []
        for bd in bundles:
            rows.append(
                [
                    make_button(
                        f"VIP · {bd.title} ({len(bd.channel_ids)})",
                        icon=ic.VIP,
                        callback_data=f"adm:usr:gbd:{uid}:{bd.id}",
                        style="primary",
                    )
                ]
            )
        for ch in channels:
            rows.append([make_button(ch.title, icon=ic.CHANNEL, callback_data=f"adm:usr:gch:{uid}:{ch.chat_id}")])
        rows.append([make_button("Назад", icon=ic.BACK, callback_data=f"adm:usr:view:{uid}")])
        await render_screen_message(
            query,
            f"{ic.PLUS_CIRCLE} Выберите канал или VIP-пакет для выдачи доступа юзеру <code>{uid}</code>:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data.startswith("adm:usr:gch:") | F.data.startswith("adm:usr:gbd:"))
    async def user_grant_ask_days(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        parts = query.data.split(":", 4)
        if len(parts) != 5:
            return
        kind = "bd" if parts[2] == "gbd" else "ch"
        try:
            uid, tid = int(parts[3]), int(parts[4])
        except ValueError:
            return
        await _safe_ans(query)
        await state.set_state(OpsState.GRANT_DAYS)
        await state.update_data(target_uid=uid, target_kind=kind, target_id=tid)
        await render_screen_message(
            query,
            f"{ic.CALENDAR} Введите количество дней доступа (например, <code>30</code>).",
            reply_markup=_cancel_markup(f"adm:usr:view:{uid}"),
        )

    @router.message(OpsState.GRANT_DAYS, owner_msg, F.text, ~F.text.startswith("/"))
    async def user_grant_finish(message: Message, state: FSMContext) -> None:
        if not message.text:
            return
        data = await state.get_data()
        uid = int(data["target_uid"])
        if not message.text.strip().isdigit():
            await message.answer("Введите целое число дней.", reply_markup=_cancel_markup(f"adm:usr:view:{uid}"))
            return
        days = int(message.text.strip())
        kind, tid = data["target_kind"], int(data["target_id"])
        try:
            if kind == "bd":
                bd = store.bundle(tid)
                if not bd or not bd.channel_ids:
                    raise ValueError("VIP-пакет не найден или пуст")
                max_exp = 0
                for cid in bd.channel_ids:
                    sub = store.grant_manual_access(uid, cid, days, source="manual")
                    max_exp = max(max_exp, sub.expires_at)
                if message.bot:
                    ulang = store.user_lang(uid)
                    title = store.resolve_bundle_view(bd, ulang)[0]
                    with suppress(TelegramAPIError):
                        await send_rich_message(
                            message.bot,
                            uid,
                            tr(
                                ulang,
                                "manual_grant_notice",
                                title=html.escape(title),
                                days=days,
                                expires_at=format_date(max_exp, ulang),
                            ),
                        )
            else:
                sub = store.grant_manual_access(uid, tid, days, source="manual")
                ch = store.channel(tid)
                if message.bot and ch:
                    ulang = store.user_lang(uid)
                    title = store.resolve_channel_view(ch, ulang)[0]
                    with suppress(TelegramAPIError):
                        await send_rich_message(
                            message.bot,
                            uid,
                            tr(
                                ulang,
                                "manual_grant_notice",
                                title=html.escape(title),
                                days=days,
                                expires_at=format_date(sub.expires_at, ulang),
                            ),
                        )
        except ValueError as exc:
            await message.answer(str(exc), reply_markup=_cancel_markup(f"adm:usr:view:{uid}"))
            return
        await state.clear()
        text, markup = _user_profile_view(store, uid, notice=f"Доступ выдан на {days} дн.")
        await render_screen_message(message, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:usr:rev:"))
    async def user_revoke(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        try:
            _, _, _, raw_uid, raw_cid = query.data.split(":", 4)
            uid, cid = int(raw_uid), int(raw_cid)
        except ValueError:
            return
        store.revoke_subscription(uid, cid)
        kicked = await access.revoke_member(uid, cid) if access else False
        msg = "Подписка снята" + (" и юзер удалён из канала" if kicked else "")
        await _safe_ans(query, msg, alert=True)
        text, markup = _user_profile_view(store, uid, notice=msg)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:usr:reflist:"))
    async def user_refund_list(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        try:
            uid = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        payments = [
            (rowid, p)
            for rowid, p in store.user_payments_with_rowid(uid, limit=15)
            if not p.refunded_at and p.stars > 0 and not p.telegram_charge_id.startswith("promo:")
        ]
        await _safe_ans(query)
        rows = [
            [
                make_button(
                    f"{p.stars} ⭐ ({p.days}д) · {format_date(p.paid_at, 'ru')}",
                    icon=ic.REFUND,
                    callback_data=f"adm:usr:rf:{uid}:{rowid}",
                    style="danger",
                )
            ]
            for rowid, p in payments
        ]
        rows.append([make_button("Назад", icon=ic.BACK, callback_data=f"adm:usr:view:{uid}")])
        await render_screen_message(
            query,
            f"{ic.REFUND} <b>Возврат Telegram Stars</b> · юзер <code>{uid}</code>\n\nВыберите платёж для возврата:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data.startswith("adm:usr:rf:"))
    async def user_refund_execute(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data or not query.message or not query.message.bot:
            return
        try:
            _, _, _, raw_uid, raw_rowid = query.data.split(":", 4)
            uid, rowid = int(raw_uid), int(raw_rowid)
        except ValueError:
            return
        pay = store.payment_by_rowid(rowid)
        if (
            pay is None
            or pay.user_id != uid
            or pay.refunded_at is not None
            or pay.stars <= 0
            or pay.telegram_charge_id.startswith("promo:")
        ):
            await _safe_ans(query, "Платёж не найден или уже возвращён", alert=True)
            return
        try:
            await query.message.bot.refund_star_payment(
                user_id=uid, telegram_payment_charge_id=pay.telegram_charge_id
            )
        except TelegramAPIError as exc:
            await _safe_ans(query, plain_alert(f"Ошибка Telegram: {exc}"), alert=True)
            return
        store.mark_payment_refunded(pay.telegram_charge_id)
        ulang = store.user_lang(uid)
        with suppress(TelegramAPIError):
            await send_rich_message(query.message.bot, uid, tr(ulang, "refund_notice", stars=pay.stars))
        if store.get_bool_setting("notify_refund", _SETTING_DEFAULTS["notify_refund"]):
            actor = query.from_user.id if query.from_user else 0
            actor_line = f"\nИнициатор: <code>{actor}</code>" if len(owners) > 1 and actor else ""
            receipt_text = (
                f"{ic.REFUND} <b>Возврат выполнен</b>\n"
                f"<blockquote>Юзер: <code>{uid}</code> · Сумма: <b>{pay.stars} ⭐</b>\n"
                f"Charge ID: <code>{html.escape(pay.telegram_charge_id)}</code>"
                f"{actor_line}</blockquote>"
            )
            for oid in sorted(owners):
                with suppress(TelegramAPIError):
                    await send_rich_message(query.message.bot, oid, receipt_text)
        await _safe_ans(query, f"Возврат {pay.stars} ⭐ выполнен!", alert=True)
        text, markup = _user_profile_view(store, uid, notice=f"Выполнен возврат {pay.stars} ⭐")
        await render_screen_message(query, text, reply_markup=markup)

    # ------------------------------------------------------------------
    # Promo Codes (with scope picker: All / Channel / VIP Bundle)
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "adm:prm:list")
    async def promos_list(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await state.clear()
        await _safe_ans(query)
        text, markup = _promos_list_view(store)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data == "adm:prm:new")
    async def promo_new_kind(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await state.clear()
        await _safe_ans(query)
        rows = [
            [make_button("Скидка в % (1–100%)", icon=ic.TAG, callback_data="adm:prm:kind:percent")],
            [make_button("Скидка в Stars", icon=ic.STAR, callback_data="adm:prm:kind:stars")],
            [make_button("Бесплатные пробные дни", icon=ic.GIFT, callback_data="adm:prm:kind:trial", style="success")],
            [make_button("К промокодам", icon=ic.BACK, callback_data="adm:prm:list")],
        ]
        await render_screen_message(
            query,
            f"{ic.PLUS_CIRCLE} <b>Создание промокода</b>\n\nШаг 1/5 — выберите тип:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data.startswith("adm:prm:kind:"))
    async def promo_pick_scope(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        kind = query.data.rsplit(":", 1)[1]
        if kind not in {"percent", "stars", "trial"}:
            return
        await _safe_ans(query)
        await state.update_data(promo_kind=kind)
        rows: list[list[InlineKeyboardButton]] = [
            [make_button("Все каналы и пакеты", icon=ic.LAYERS, callback_data="adm:prm:sc:all:0", style="primary")]
        ]
        for ch in store.channels(include_hidden=True):
            rows.append([make_button(ch.title, icon=ic.CHANNEL, callback_data=f"adm:prm:sc:channel:{ch.chat_id}")])
        for bd in store.bundles(include_hidden=True):
            rows.append([make_button(f"VIP · {bd.title}", icon=ic.VIP, callback_data=f"adm:prm:sc:bundle:{bd.id}")])
        rows.append([make_button("Отмена", icon=ic.CLOSE_CIRCLE, callback_data="adm:prm:list", style="danger")])
        await render_screen_message(
            query,
            f"{ic.TAG} <b>Область действия</b>\n\nШаг 2/5 — на что будет действовать промокод?",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data.startswith("adm:prm:sc:"))
    async def promo_ask_code(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        try:
            _, _, _, scope, raw_tid = query.data.split(":", 4)
            target_id = None if scope == "all" else int(raw_tid)
        except ValueError:
            return
        if scope not in {"all", "channel", "bundle"}:
            return
        await _safe_ans(query)
        await state.update_data(
            promo_target_type=None if scope == "all" else scope,
            promo_target_id=target_id,
        )
        await state.set_state(OpsState.PROMO_CODE)
        await render_screen_message(
            query,
            f"{ic.EDIT} Шаг 3/5 — введите код (латиница/цифры, например <code>VIP20</code>) или <code>auto</code>.",
            reply_markup=_cancel_markup("adm:prm:list"),
        )

    @router.message(OpsState.PROMO_CODE, owner_msg, F.text, ~F.text.startswith("/"))
    async def promo_code_val(message: Message, state: FSMContext) -> None:
        if not message.text:
            return
        raw = message.text.strip()
        code = f"VIP{secrets.token_hex(3).upper()}" if raw.lower() == "auto" else raw.upper()
        if not 2 <= len(code) <= 32 or not all(ch.isascii() and (ch.isalnum() or ch in "_-") for ch in code):
            await message.answer(
                "Код должен быть от 2 до 32 символов (только латиница A-Z, цифры 0-9, _ и -).",
                reply_markup=_cancel_markup("adm:prm:list"),
            )
            return
        if store.promo(code) is not None:
            await message.answer(
                f"Промокод <code>{html.escape(code)}</code> уже существует. Введите другой код.",
                reply_markup=_cancel_markup("adm:prm:list"),
            )
            return
        await state.update_data(promo_code=code)
        kind = (await state.get_data())["promo_kind"]
        prompt = {
            "percent": "Введите размер скидки в % (1–100):",
            "stars": "Введите размер скидки в ⭐ (1–10000):",
            "trial": "Введите количество бесплатных дней (1–3650):",
        }[kind]
        await state.set_state(OpsState.PROMO_VALUE)
        await message.answer(
            f"Код: <code>{html.escape(code)}</code>\nШаг 4/5 — {prompt}",
            reply_markup=_cancel_markup("adm:prm:list"),
        )

    @router.message(OpsState.PROMO_VALUE, owner_msg, F.text, ~F.text.startswith("/"))
    async def promo_value_val(message: Message, state: FSMContext) -> None:
        if not message.text or not message.text.strip().isdigit():
            await message.answer("Введите положительное целое число.", reply_markup=_cancel_markup("adm:prm:list"))
            return
        val = int(message.text.strip())
        kind = (await state.get_data()).get("promo_kind", "percent")
        limits = {"percent": (1, 100), "stars": (1, 10_000), "trial": (1, 3650)}
        lo, hi = limits.get(kind, (1, 10_000))
        if not lo <= val <= hi:
            await message.answer(
                f"Введите целое число от {lo} до {hi}.",
                reply_markup=_cancel_markup("adm:prm:list"),
            )
            return
        await state.update_data(promo_value=val)
        await state.set_state(OpsState.PROMO_LIMIT)
        await message.answer(
            "Введите лимит активаций (<code>0</code> = безлимит):",
            reply_markup=_cancel_markup("adm:prm:list"),
        )

    @router.message(OpsState.PROMO_LIMIT, owner_msg, F.text, ~F.text.startswith("/"))
    async def promo_limit_val(message: Message, state: FSMContext) -> None:
        if not message.text or not message.text.strip().isdigit():
            await message.answer("Введите целое число (0 = безлимит).", reply_markup=_cancel_markup("adm:prm:list"))
            return
        lim = int(message.text.strip())
        await state.update_data(promo_limit=lim if lim > 0 else None)
        await state.set_state(OpsState.PROMO_EXPIRE)
        await message.answer(
            "Шаг 5/5 — через сколько дней промокод истечёт? (<code>0</code> = бессрочный):",
            reply_markup=_cancel_markup("adm:prm:list"),
        )

    @router.message(OpsState.PROMO_EXPIRE, owner_msg, F.text, ~F.text.startswith("/"))
    async def promo_expire_val(message: Message, state: FSMContext) -> None:
        if not message.text or not message.text.strip().isdigit():
            await message.answer("Введите целое число дней (0 = бессрочный).", reply_markup=_cancel_markup("adm:prm:list"))
            return
        exp_days = int(message.text.strip())
        exp_at = int(time.time()) + exp_days * 86400 if exp_days > 0 else None
        data = await state.get_data()
        try:
            created = store.create_promo(
                data["promo_code"],
                data["promo_kind"],
                data["promo_value"],
                max_uses=data.get("promo_limit"),
                expires_at=exp_at,
                target_type=data.get("promo_target_type"),
                target_id=data.get("promo_target_id"),
            )
        except ValueError as exc:
            await message.answer(f"Ошибка: {html.escape(str(exc))}", reply_markup=_cancel_markup("adm:prm:list"))
            await state.clear()
            return
        await state.clear()
        text, markup = _promo_detail_view(store, created.code, notice="Промокод создан")
        await render_screen_message(message, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:prm:view:"))
    async def promo_view(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        code = query.data.rsplit(":", 1)[1]
        await _safe_ans(query)
        text, markup = _promo_detail_view(store, code)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:prm:tog:"))
    async def promo_toggle(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        code = query.data.rsplit(":", 1)[1]
        try:
            store.toggle_promo(code)
        except ValueError as exc:
            await _safe_ans(query, str(exc), alert=True)
            return
        await _safe_ans(query, "Статус обновлён")
        text, markup = _promo_detail_view(store, code)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:prm:del:"))
    async def promo_delete(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        code = query.data.rsplit(":", 1)[1]
        store.delete_promo(code)
        await _safe_ans(query, "Промокод удалён")
        text, markup = _promos_list_view(store)
        await render_screen_message(query, text, reply_markup=markup)

    # ------------------------------------------------------------------
    # Referral Settings
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "adm:ref:menu")
    async def ref_menu(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await state.clear()
        await _safe_ans(query)
        text, markup = _ref_settings_view(store)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data == "adm:ref:tog")
    async def ref_toggle(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners):
            return
        cur = store.get_bool_setting("ref_enabled", True)
        store.set_setting("ref_enabled", "0" if cur else "1")
        await _safe_ans(query, "Обновлено")
        text, markup = _ref_settings_view(store)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data == "adm:ref:days")
    async def ref_days_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await _safe_ans(query)
        await state.set_state(OpsState.REF_DAYS)
        await render_screen_message(
            query,
            f"{ic.CALENDAR} Сколько бонусных дней начислять рефереру за первую покупку друга? (<code>0</code> = отключить)",
            reply_markup=_cancel_markup("adm:ref:menu"),
        )

    @router.message(OpsState.REF_DAYS, owner_msg, F.text, ~F.text.startswith("/"))
    async def ref_days_save(message: Message, state: FSMContext) -> None:
        if not message.text or not message.text.strip().isdigit():
            await message.answer("Введите целое число >= 0.", reply_markup=_cancel_markup("adm:ref:menu"))
            return
        days_val = int(message.text.strip())
        if days_val > 3650:
            await message.answer("Введите число от 0 до 3650.", reply_markup=_cancel_markup("adm:ref:menu"))
            return
        store.set_setting("ref_reward_days", str(days_val))
        await state.clear()
        text, markup = _ref_settings_view(store, notice="Бонусные дни обновлены")
        await render_screen_message(message, text, reply_markup=markup)

    @router.callback_query(F.data == "adm:ref:disc")
    async def ref_disc_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await _safe_ans(query)
        await state.set_state(OpsState.REF_DISCOUNT)
        await render_screen_message(
            query,
            f"{ic.TAG} Какую скидку (%) выдавать приглашённому другу на первую покупку? (0–90)",
            reply_markup=_cancel_markup("adm:ref:menu"),
        )

    @router.message(OpsState.REF_DISCOUNT, owner_msg, F.text, ~F.text.startswith("/"))
    async def ref_disc_save(message: Message, state: FSMContext) -> None:
        if not message.text or not message.text.strip().isdigit():
            await message.answer("Введите число от 0 до 90.", reply_markup=_cancel_markup("adm:ref:menu"))
            return
        val = int(message.text.strip())
        if not 0 <= val <= 90:
            await message.answer("Введите число от 0 до 90.", reply_markup=_cancel_markup("adm:ref:menu"))
            return
        store.set_setting("ref_discount_percent", str(val))
        await state.clear()
        text, markup = _ref_settings_view(store, notice="Скидка другу обновлена")
        await render_screen_message(message, text, reply_markup=markup)

    @router.callback_query(F.data == "adm:ref:ch")
    async def ref_pick_channel(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners):
            return
        await _safe_ans(query)
        rows = [[make_button("Авто (активный или промокод)", icon=ic.RENEW, callback_data="adm:ref:setch:0", style="primary")]]
        for ch in store.channels(include_hidden=True):
            rows.append([make_button(ch.title, icon=ic.CHANNEL, callback_data=f"adm:ref:setch:{ch.chat_id}")])
        rows.append([make_button("Назад", icon=ic.BACK, callback_data="adm:ref:menu")])
        await render_screen_message(
            query,
            f"{ic.CHANNEL} Выберите целевой канал для начисления реферальных дней:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data.startswith("adm:ref:setch:"))
    async def ref_set_channel(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        raw_cid = query.data.rsplit(":", 1)[1]
        try:
            int(raw_cid)
        except ValueError:
            return
        store.set_setting("ref_target_channel_id", raw_cid)
        await _safe_ans(query, "Сохранено")
        text, markup = _ref_settings_view(store, notice="Целевой канал обновлён")
        await render_screen_message(query, text, reply_markup=markup)

    # ------------------------------------------------------------------
    # Segmented Broadcasts
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "adm:bc:menu")
    async def bc_menu(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await state.clear()
        await _safe_ans(query)
        cnt_all = len(store.segment_user_ids("all"))
        cnt_act = len(store.segment_user_ids("active"))
        cnt_exp = len(store.segment_user_ids("expired"))
        cnt_non = len(store.segment_user_ids("non_buyers"))
        rows = [
            [
                make_button(f"Всем ({cnt_all})", icon=ic.USERS, callback_data="adm:bc:seg:all", style="primary"),
                make_button(f"Активным ({cnt_act})", icon=ic.KEY, callback_data="adm:bc:seg:active"),
            ],
            [
                make_button(f"Истёкшие ({cnt_exp})", icon=ic.CLOCK, callback_data="adm:bc:seg:expired"),
                make_button(f"Без покупок ({cnt_non})", icon=ic.USER, callback_data="adm:bc:seg:non_buyers"),
            ],
            [
                make_button("По языку", icon=ic.GLOBE, callback_data="adm:bc:seg:lang_pick"),
                make_button("По каналу", icon=ic.CHANNEL, callback_data="adm:bc:seg:ch_pick"),
            ],
            [make_button("История рассылок", icon=ic.CLIPBOARD, callback_data="adm:bc:hist")],
            [make_button("В панель", icon=ic.BACK, callback_data="adm:menu")],
        ]
        await render_screen_message(
            query,
            f"{ic.SEND} <b>Рассылки по сегментам</b>\n\n"
            "<blockquote>Выберите аудиторию — можно отправлять текст, фото, видео, GIF, прем-эмодзи и URL-кнопки.</blockquote>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @router.callback_query(F.data == "adm:bc:hist")
    async def bc_history(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners):
            return
        await _safe_ans(query)
        items = store.recent_broadcasts(8)
        if not items:
            text = f"{ic.CLIPBOARD} <b>История рассылок</b>\n\n<blockquote>Рассылок ещё не было.</blockquote>"
        else:
            lines = []
            for b in items:
                seg = f"{b['segment']}:{b['segment_arg']}" if b["segment_arg"] else b["segment"]
                lines.append(
                    f"• #{b['id']} ({format_date(b['created_at'], 'ru')}) [{html.escape(seg)}] — "
                    f"<b>{b['sent']}/{b['total']}</b> (ош.: {b['failed']})"
                )
            text = f"{ic.CLIPBOARD} <b>История рассылок</b>\n\n<blockquote>" + "\n".join(lines) + "</blockquote>"
        await render_screen_message(
            query,
            text,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[make_button("К рассылкам", icon=ic.BACK, callback_data="adm:bc:menu")]]
            ),
        )

    async def _ask_bc_content(query: CallbackQuery, state: FSMContext, segment: str, seg_arg: str | None) -> None:
        recipients = store.segment_user_ids(segment, seg_arg)
        if not recipients:
            await _safe_ans(query, "В этом сегменте пока 0 получателей", alert=True)
            return
        await _safe_ans(query)
        await state.set_state(OpsState.BC_CONTENT)
        await state.update_data(bc_segment=segment, bc_arg=seg_arg, bc_buttons=[])
        await render_screen_message(
            query,
            f"{ic.EDIT} <b>Контент рассылки</b> · получателей: <b>{len(recipients)}</b>\n\n"
            "Отправьте текст или фото/видео/GIF с подписью. Поддерживаются HTML и <b>премиум-эмодзи</b>.",
            reply_markup=_cancel_markup("adm:bc:menu"),
        )

    @router.callback_query(F.data.startswith("adm:bc:seg:"))
    async def bc_pick_segment(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        seg = query.data.rsplit(":", 1)[1]
        if seg == "lang_pick":
            await _safe_ans(query)
            rows: list[list[InlineKeyboardButton]] = []
            pair: list[InlineKeyboardButton] = []
            for c in LANGUAGES:
                pair.append(
                    make_button(
                        f"{LANGUAGE_NAMES[c]} ({len(store.segment_user_ids('lang', c))})",
                        callback_data=f"adm:bc:segl:{c}",
                    )
                )
                if len(pair) == 2:
                    rows.append(pair)
                    pair = []
            if pair:
                rows.append(pair)
            rows.append([make_button("Назад", icon=ic.BACK, callback_data="adm:bc:menu")])
            await render_screen_message(
                query, f"{ic.GLOBE} Выберите язык аудитории:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
            )
            return
        if seg == "ch_pick":
            await _safe_ans(query)
            rows = [
                [
                    make_button(
                        f"{ch.title} ({len(store.segment_user_ids('channel', str(ch.chat_id)))})",
                        icon=ic.CHANNEL,
                        callback_data=f"adm:bc:segc:{ch.chat_id}",
                    )
                ]
                for ch in store.channels(include_hidden=True)
            ]
            rows.append([make_button("Назад", icon=ic.BACK, callback_data="adm:bc:menu")])
            await render_screen_message(
                query, f"{ic.CHANNEL} Выберите канал:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
            )
            return
        await _ask_bc_content(query, state, seg, None)

    @router.callback_query(F.data.startswith("adm:bc:segl:"))
    async def bc_seg_lang(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        await _ask_bc_content(query, state, "lang", query.data.rsplit(":", 1)[1])

    @router.callback_query(F.data.startswith("adm:bc:segc:"))
    async def bc_seg_ch(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        raw_cid = query.data.rsplit(":", 1)[1]
        try:
            int(raw_cid)
        except ValueError:
            return
        await _ask_bc_content(query, state, "channel", raw_cid)

    async def _show_bc_confirm(target: Message | CallbackQuery, state: FSMContext) -> None:
        data = await state.get_data()
        recipients = store.segment_user_ids(data["bc_segment"], data.get("bc_arg"))
        buttons: list[dict[str, Any]] = data.get("bc_buttons", [])
        rows: list[list[InlineKeyboardButton]] = [
            [make_button(btn["text"], url=btn["url"], emoji_id=btn.get("emoji_id") or ic.LINK.id, style=btn.get("style"))]
            for btn in buttons
        ]
        rows.append([make_button("Добавить URL-кнопку", icon=ic.LINK, callback_data="adm:bc:addbtn")])
        if buttons:
            rows.append([make_button("Очистить кнопки", icon=ic.TRASH, callback_data="adm:bc:clrbtn", style="danger")])
        rows.append(
            [
                make_button(f"Отправить ({len(recipients)})", icon=ic.SEND, callback_data="adm:bc:go", style="success"),
                make_button("Отмена", icon=ic.CLOSE_CIRCLE, callback_data="adm:bc:menu", style="danger"),
            ]
        )
        await render_screen_message(
            target,
            data.get("bc_text") or " ",
            media_type=data.get("bc_media_type"),
            media_file_id=data.get("bc_media_file_id"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            force_new=isinstance(target, Message),
        )

    @router.message(OpsState.BC_CONTENT, owner_msg)
    async def bc_receive_content(message: Message, state: FSMContext) -> None:
        if message.text and message.text.startswith("/"):
            return
        rich_html = extract_html(message)
        media = extract_media(message)
        if not rich_html and not media:
            await message.answer("Отправьте текст, фото, видео или GIF.", reply_markup=_cancel_markup("adm:bc:menu"))
            return
        await state.update_data(
            bc_text=rich_html,
            bc_media_type=media[0] if media else None,
            bc_media_file_id=media[1] if media else None,
        )
        await state.set_state(None)
        await _show_bc_confirm(message, state)

    @router.callback_query(F.data == "adm:bc:addbtn")
    async def bc_add_btn_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await _safe_ans(query)
        await state.set_state(OpsState.BC_BTN_TEXT)
        if query.message:
            await query.message.answer(
                "Отправьте текст URL-кнопки (можно с прем-эмодзи в начале).",
                reply_markup=_cancel_markup("adm:bc:menu"),
            )

    @router.message(OpsState.BC_BTN_TEXT, owner_msg, F.text, ~F.text.startswith("/"))
    async def bc_add_btn_text(message: Message, state: FSMContext) -> None:
        label, emoji_id = extract_button_label_and_emoji(message)
        if not label:
            await message.answer(
                "Текст кнопки не может быть пустым. Отправьте название (можно с прем-эмодзи в начале).",
                reply_markup=_cancel_markup("adm:bc:menu"),
            )
            return
        await state.update_data(bc_tmp_text=label[:64], bc_tmp_emoji=emoji_id)
        await state.set_state(OpsState.BC_BTN_URL)
        await message.answer("Отправьте ссылку (https://... или tg://...):", reply_markup=_cancel_markup("adm:bc:menu"))

    @router.message(OpsState.BC_BTN_URL, owner_msg, F.text, ~F.text.startswith("/"))
    async def bc_add_btn_url(message: Message, state: FSMContext) -> None:
        if not message.text:
            return
        url = message.text.strip()
        if not url.startswith(("https://", "http://", "tg://")):
            await message.answer(
                "URL должен начинаться с https://, http:// или tg://",
                reply_markup=_cancel_markup("adm:bc:menu"),
            )
            return
        data = await state.get_data()
        if "bc_tmp_text" not in data:
            await state.clear()
            return
        btns = list(data.get("bc_buttons", []))
        btns.append({"text": data["bc_tmp_text"], "url": url, "emoji_id": data.get("bc_tmp_emoji"), "style": "primary"})
        await state.update_data(bc_buttons=btns)
        await state.set_state(None)
        await _show_bc_confirm(message, state)

    @router.callback_query(F.data == "adm:bc:clrbtn")
    async def bc_clear_btns(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        data = await state.get_data()
        if "bc_segment" not in data:
            await _safe_ans(query, "Рассылка не подготовлена", alert=True)
            return
        await state.update_data(bc_buttons=[])
        await _safe_ans(query, "Кнопки очищены")
        await _show_bc_confirm(query, state)

    @router.callback_query(F.data == "adm:bc:go")
    async def bc_launch(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners) or not query.message or not query.message.bot:
            return
        data = await state.get_data()
        if "bc_segment" not in data:
            await _safe_ans(query, "Рассылка не подготовлена", alert=True)
            return
        recipients = store.segment_user_ids(data["bc_segment"], data.get("bc_arg"))
        buttons = list(data.get("bc_buttons", []))
        markup = (
            InlineKeyboardMarkup(
                inline_keyboard=[
                    [make_button(b["text"], url=b["url"], emoji_id=b.get("emoji_id") or ic.LINK.id, style=b.get("style"))]
                    for b in buttons
                ]
            )
            if buttons
            else None
        )
        bc_id = store.create_broadcast(
            data["bc_segment"],
            data.get("bc_arg"),
            data.get("bc_text"),
            data.get("bc_media_type"),
            data.get("bc_media_file_id"),
            buttons,
            len(recipients),
        )
        await state.clear()
        await _safe_ans(query, "Рассылка запущена!")
        bot = query.message.bot
        status_msg = await send_rich_message(
            bot, query.message.chat.id, f"{ic.SEND} Рассылка #{bc_id} запущена: 0 / {len(recipients)}…"
        )

        async def _safe_edit_status(text_html: str) -> None:
            try:
                await status_msg.edit_text(text_html, parse_mode="HTML")
            except TelegramBadRequest:
                with suppress(TelegramAPIError):
                    await status_msg.edit_text(strip_tg_emoji_tags(text_html), parse_mode="HTML")
            except TelegramAPIError:
                pass

        async def _worker() -> None:
            sent = failed = 0
            text_body = data.get("bc_text") or " "
            mtype = data.get("bc_media_type")
            mfid = data.get("bc_media_file_id")
            for idx, uid in enumerate(recipients, 1):
                try:
                    await send_rich_message(
                        bot, uid, text_body, media_type=mtype, media_file_id=mfid, reply_markup=markup
                    )
                    sent += 1
                except TelegramRetryAfter as exc:
                    await asyncio.sleep(float(exc.retry_after) + 0.5)
                    try:
                        await send_rich_message(
                            bot, uid, text_body, media_type=mtype, media_file_id=mfid, reply_markup=markup
                        )
                        sent += 1
                    except Exception:  # noqa: BLE001
                        failed += 1
                except TelegramForbiddenError:
                    store.set_user_blocked(uid, True)
                    failed += 1
                except Exception:  # noqa: BLE001
                    failed += 1
                if idx % 25 == 0:
                    await _safe_edit_status(
                        f"{ic.SEND} Рассылка #{bc_id}: {idx} / {len(recipients)} (успешно: {sent} · ош.: {failed})"
                    )
                await asyncio.sleep(0.04)
            store.finish_broadcast(bc_id, sent, failed)
            await _safe_edit_status(
                f"{ic.VERIFIED} <b>Рассылка #{bc_id} завершена!</b>\n\n"
                f"<blockquote>Всего: {len(recipients)}\nДоставлено: <b>{sent}</b>\nОшибок / заблокировали: <b>{failed}</b></blockquote>"
            )

        task = asyncio.create_task(_worker())
        background_tasks.add(task)
        task.add_done_callback(background_tasks.discard)

    # ------------------------------------------------------------------
    # Settings, Owner Notifications & Premium Emoji Self-Test
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "adm:cfg:menu")
    async def cfg_menu(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await state.clear()
        await _safe_ans(query)
        text, markup = _settings_view(store, owner_count=len(owners))
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:cfg:tog:"))
    async def cfg_toggle(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        key = query.data.rsplit(":", 1)[1]
        if key not in _SETTING_DEFAULTS:
            return
        cur = store.get_bool_setting(key, _SETTING_DEFAULTS[key])
        store.set_setting(key, "0" if cur else "1")
        await _safe_ans(query, "Обновлено")
        text, markup = _settings_view(store, owner_count=len(owners))
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:cfg:dlang:"))
    async def cfg_dlang(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        lang = query.data.rsplit(":", 1)[1]
        if lang not in LANGUAGES:
            return
        store.set_setting("default_lang", lang)
        await _safe_ans(query, f"Язык по умолчанию: {LANGUAGE_NAMES[lang]}")
        text, markup = _settings_view(store, owner_count=len(owners))
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data == "adm:cfg:rate")
    async def cfg_rate_start(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await _safe_ans(query)
        await state.set_state(OpsState.CFG_RATE)
        await render_screen_message(
            query,
            f"{ic.DOLLAR} Отправьте курс 1 ⭐ в USD (например, <code>0.013</code>).",
            reply_markup=_cancel_markup("adm:cfg:menu"),
        )

    @router.message(OpsState.CFG_RATE, owner_msg, F.text, ~F.text.startswith("/"))
    async def cfg_rate_save(message: Message, state: FSMContext) -> None:
        if not message.text:
            return
        try:
            rate = float(message.text.strip().replace(",", "."))
            if not 0.0001 <= rate <= 10.0:
                raise ValueError
        except ValueError:
            await message.answer("Введите корректное число (например, 0.013).", reply_markup=_cancel_markup("adm:cfg:menu"))
            return
        store.set_setting("stars_usd_rate", f"{rate:.5f}")
        await state.clear()
        text, markup = _settings_view(store, notice=f"Курс обновлён: ${rate:.4f}", owner_count=len(owners))
        await render_screen_message(message, text, reply_markup=markup)

    @router.callback_query(F.data == "adm:cfg:cmds")
    async def cfg_sync_cmds(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.message or not query.message.bot:
            return
        await sync_localized_commands(query.message.bot, store.default_lang())
        await _safe_ans(query, f"Команды меню обновлены для всех {len(LANGUAGES)} языков!", alert=True)

    @router.callback_query(F.data == "adm:cfg:testemoji")
    async def cfg_test_emoji(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.message or not query.message.bot:
            return
        await _safe_ans(query)
        test_markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    make_button("Primary + Star", icon=ic.STAR, callback_data="adm:noop", style="primary"),
                    make_button("Success + VIP", icon=ic.VIP, callback_data="adm:noop", style="success"),
                ],
                [make_button("Назад в настройки", icon=ic.BACK, callback_data="adm:cfg:menu")],
            ]
        )
        try:
            await query.message.bot.send_message(
                query.message.chat.id,
                f"{ic.VERIFIED} <b>Тест {ic.PACK_NAME} пройден!</b>\n\n"
                f"<blockquote>Telegram разрешает этому боту отображать премиум-эмодзи в тексте "
                f"({ic.SHOP} {ic.VIP} {ic.STAR} {ic.KEY} {ic.BAR_CHART}) и на цветных кнопках.</blockquote>",
                parse_mode="HTML",
                reply_markup=test_markup,
            )
        except TelegramBadRequest as exc:
            await query.message.answer(
                f"⚠️ <b>Telegram отклонил прем-эмодзи:</b>\n<code>{html.escape(str(exc))}</code>\n\n"
                "Бот автоматически переключится на безопасный fallback. Чтобы включить иконки, "
                "нужен Telegram Premium у владельца бота (или Fragment-юзернейм для бота).",
                parse_mode="HTML",
            )

    # ------------------------------------------------------------------
    # Automated Nudges (Abandoned Checkout & Win-Back)
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "adm:ndg:menu")
    async def nudges_menu(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await state.clear()
        await _safe_ans(query)
        text, markup = _nudges_view(store)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:ndg:tog:"))
    async def nudges_toggle(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        which = query.data.rsplit(":", 1)[1]
        key = {"checkout": "nudge_checkout_enabled", "winback": "nudge_winback_enabled"}.get(which)
        if not key:
            return
        cur = store.get_bool_setting(key, True)
        store.set_setting(key, "0" if cur else "1")
        await _safe_ans(query, "Обновлено")
        text, markup = _nudges_view(store)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:ndg:cdelay:"))
    async def nudges_checkout_delay(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        try:
            mins = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        if mins not in {30, 60, 120, 240}:
            return
        store.set_setting("nudge_checkout_delay_min", str(mins))
        await _safe_ans(query, "Задержка обновлена")
        text, markup = _nudges_view(store)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:ndg:cdisc:"))
    async def nudges_checkout_disc(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        try:
            pct = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        if not 0 <= pct <= 50:
            return
        store.set_setting("nudge_checkout_discount", str(pct))
        await _safe_ans(query, "Скидка обновлена")
        text, markup = _nudges_view(store)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:ndg:wdelay:"))
    async def nudges_winback_delay(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        try:
            days = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        if days not in {1, 3, 7, 14}:
            return
        store.set_setting("nudge_winback_days", str(days))
        await _safe_ans(query, "Интервал обновлён")
        text, markup = _nudges_view(store)
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:ndg:wdisc:"))
    async def nudges_winback_disc(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        try:
            pct = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        if not 0 <= pct <= 50:
            return
        store.set_setting("nudge_winback_discount", str(pct))
        await _safe_ans(query, "Скидка обновлена")
        text, markup = _nudges_view(store)
        await render_screen_message(query, text, reply_markup=markup)

    # ------------------------------------------------------------------
    # SQLite Backups to Owner Chats
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "adm:bkp:menu")
    async def backup_menu(query: CallbackQuery, state: FSMContext) -> None:
        if not _is_owner_cb(query, owners):
            return
        await state.clear()
        await _safe_ans(query)
        text, markup = _backup_view(store, owner_count=len(owners))
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data == "adm:bkp:tog")
    async def backup_toggle(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners):
            return
        cur = store.get_bool_setting("backup_enabled", True)
        store.set_setting("backup_enabled", "0" if cur else "1")
        await _safe_ans(query, "Автобэкап выключен" if cur else "Автобэкап включён")
        text, markup = _backup_view(store, owner_count=len(owners))
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.startswith("adm:bkp:int:"))
    async def backup_interval(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.data:
            return
        try:
            hrs = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            return
        if hrs not in {12, 24, 72, 168}:
            return
        store.set_setting("backup_interval_hours", str(hrs))
        await _safe_ans(query, "Периодичность обновлена")
        text, markup = _backup_view(store, owner_count=len(owners))
        await render_screen_message(query, text, reply_markup=markup)

    @router.callback_query(F.data.in_({"adm:bkp:now", "adm:bkp:all"}))
    async def backup_run_now(query: CallbackQuery) -> None:
        if not _is_owner_cb(query, owners) or not query.message or not query.message.bot or not query.from_user:
            return
        await _safe_ans(query, "Создаю снимок БД…")
        runner = automation or Automation(query.message.bot, store, owners)
        targets = None if query.data == "adm:bkp:all" else [query.from_user.id]
        res = await runner.send_backup(target_chat_ids=targets, manual=True)
        note = (
            f"Бэкап {res['filename']} отправлен ({res['delivered']} из {res['delivered'] + res['failed']})"
            if res["delivered"]
            else "Не удалось отправить файл бэкапа в Telegram"
        )
        text, markup = _backup_view(store, notice=note, owner_count=len(owners))
        await render_screen_message(query, text, reply_markup=markup)

    return router
