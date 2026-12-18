"""Customer-facing unified inline menus, deep links, promos, referrals, and i18n."""
from __future__ import annotations

import html
import secrets
from contextlib import suppress

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
)

from . import icons as ic
from .access import Access
from .i18n import LANGUAGE_NAMES, LANGUAGES, format_date, tr
from .owners import OwnerSpec, normalize_owner_ids
from .rich import make_button, plain_alert, render_screen_message, send_rich_message
from .store import PromoCode, Store
from .ui import (
    CATALOG,
    HELP,
    MY_SUBSCRIPTIONS,
    ScreenView,
    build_bundle_view,
    build_catalog_view,
    build_channel_view,
    build_help_view,
    build_home_view,
    build_language_view,
    build_promo_view,
    build_referral_view,
    build_subscriptions_view,
    promo_description,
    resolve_screen,
    sys_button,
)


class UserState(StatesGroup):
    PROMO_CODE = State()


def _parse_start_arg(raw: str | None) -> tuple[str | None, int | None, str | None, tuple[str, int] | None]:
    """Parse /start deep link.

    Returns ``(utm_source, referrer_id, promo_code, direct_target)``.
    """
    if not raw:
        return None, None, None, None
    arg = raw.strip()
    if not arg:
        return None, None, None, None
    if arg.startswith("ref_"):
        tail = arg[4:]
        if tail.isdigit():
            return "ref", int(tail), None, None
    if arg.startswith("promo_"):
        return f"promo_{arg[6:]}", None, arg[6:].strip().upper(), None
    if arg.startswith("ch_"):
        tail = arg[3:]
        if tail.removeprefix("-").isdigit():
            return None, None, None, ("ch", int(tail))
    if arg.startswith("bd_"):
        tail = arg[3:]
        if tail.isdigit():
            return None, None, None, ("bd", int(tail))
    return arg[:64], None, None, None


def build_user_router(store: Store, access: Access, owner_id: OwnerSpec = 0) -> Router:
    router = Router(name="user")
    owners = normalize_owner_ids(owner_id)
    bot_username_cache: dict[str, str] = {}

    async def _bot_username(bot) -> str:
        if "name" not in bot_username_cache and bot is not None:
            me = await bot.get_me()
            bot_username_cache["name"] = me.username or ""
        return bot_username_cache.get("name", "")

    async def _show(target: Message | CallbackQuery, view: ScreenView, *, force_new: bool = False) -> None:
        await render_screen_message(
            target,
            view.text,
            media_type=view.media_type,
            media_file_id=view.media_file_id,
            reply_markup=view.markup,
            force_new=force_new,
        )

    def _active_promo(user_id: int) -> PromoCode | None:
        profile = store.user(user_id)
        if not profile or not profile.active_promo:
            return None
        promo, err = store.validate_promo(profile.active_promo, user_id)
        if err or promo is None:
            return None
        return promo

    async def _activate_trial_on_channel(
        target_msg: Message, user_id: int, promo: PromoCode, chat_id: int, lang: str
    ) -> None:
        channel = store.channel(chat_id)
        if not channel:
            await target_msg.answer(tr(lang, "channel_unavailable"))
            return
        redeemed, err = store.try_redeem_promo(
            promo.code, user_id, target_type="channel", target_id=chat_id
        )
        if err or redeemed is None:
            if target_msg.bot:
                await send_rich_message(target_msg.bot, user_id, tr(lang, err or "promo_invalid"))
            return
        sub = store.grant_manual_access(user_id, chat_id, redeemed.value, source="trial")
        store.log_event(user_id, "promo_applied", target_id=chat_id, meta=redeemed.code)
        title, _, _, _ = store.resolve_channel_view(channel, lang)
        rows: list[list[InlineKeyboardButton]] = []
        try:
            inv = await access.invite(user_id, chat_id)
            rows.append([sys_button(store, "join_channel", lang, url=inv)])
        except Exception as exc:  # noqa: BLE001
            inv = html.escape(str(exc))
        rows.append([sys_button(store, "back_home", lang, callback_data="ui:home")])
        if target_msg.bot:
            await send_rich_message(
                target_msg.bot,
                user_id,
                tr(
                    lang,
                    "promo_applied_trial",
                    code=html.escape(redeemed.code),
                    days=redeemed.value,
                    title=html.escape(title),
                    expires_at=format_date(sub.expires_at, lang),
                    links=inv,
                ),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            )

    async def _activate_trial_on_bundle(
        target_msg: Message, user_id: int, promo: PromoCode, bundle_id: int, lang: str
    ) -> None:
        bundle = store.bundle(bundle_id)
        if not bundle or not bundle.channel_ids:
            await target_msg.answer(tr(lang, "bundle_unavailable"))
            return
        redeemed, err = store.try_redeem_promo(
            promo.code, user_id, target_type="bundle", target_id=bundle_id
        )
        if err or redeemed is None:
            if target_msg.bot:
                await send_rich_message(target_msg.bot, user_id, tr(lang, err or "promo_invalid"))
            return
        max_exp = 0
        links: list[str] = []
        rows: list[list[InlineKeyboardButton]] = []
        for cid in bundle.channel_ids:
            sub = store.grant_manual_access(user_id, cid, redeemed.value, source="trial")
            max_exp = max(max_exp, sub.expires_at)
            ch = store.channel(cid)
            ctitle = store.resolve_channel_view(ch, lang)[0] if ch else str(cid)
            try:
                inv = await access.invite(user_id, cid)
                links.append(f"• <b>{html.escape(ctitle)}</b>: {inv}")
                rows.append(
                    [
                        sys_button(
                            store,
                            "join_channel",
                            lang,
                            url=inv,
                            text_override=tr(lang, "join_named", title=ctitle),
                        )
                    ]
                )
            except Exception as exc:  # noqa: BLE001
                links.append(f"• <b>{html.escape(ctitle)}</b>: ({html.escape(str(exc))})")
        store.log_event(user_id, "promo_applied", target_id=bundle_id, meta=redeemed.code)
        btitle, _, _, _ = store.resolve_bundle_view(bundle, lang)
        rows.append([sys_button(store, "back_home", lang, callback_data="ui:home")])
        if target_msg.bot:
            await send_rich_message(
                target_msg.bot,
                user_id,
                tr(
                    lang,
                    "promo_applied_trial",
                    code=html.escape(redeemed.code),
                    days=redeemed.value,
                    title=html.escape(btitle),
                    expires_at=format_date(max_exp, lang),
                    links="\n".join(links),
                ),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            )

    async def _apply_promo_code(
        message: Message,
        user_id: int,
        raw_code: str,
        lang: str,
        *,
        return_to: tuple[str, int] | None = None,
    ) -> bool:
        """Apply promo code. Returns True if applied (caller should clear FSM), False on retryable error."""
        promo, err = store.validate_promo(raw_code, user_id)
        if err or promo is None:
            back_cb = (
                f"ui:channel:{return_to[1]}"
                if return_to and return_to[0] == "ch"
                else f"ui:bundle:{return_to[1]}"
                if return_to and return_to[0] == "bd"
                else "ui:home"
            )
            markup = InlineKeyboardMarkup(
                inline_keyboard=[[sys_button(store, "back_home" if back_cb == "ui:home" else "back_catalog", lang, callback_data=back_cb)]]
            )
            if message.bot:
                await send_rich_message(
                    message.bot,
                    user_id,
                    tr(lang, err or "promo_invalid") + tr(lang, "promo_retry_hint"),
                    reply_markup=markup,
                )
            return False

        if promo.kind == "trial":
            if promo.target_type == "channel" and promo.target_id:
                await _activate_trial_on_channel(message, user_id, promo, promo.target_id, lang)
                return True
            if promo.target_type == "bundle" and promo.target_id:
                await _activate_trial_on_bundle(message, user_id, promo, promo.target_id, lang)
                return True
            if return_to and return_to[0] == "ch":
                await _activate_trial_on_channel(message, user_id, promo, return_to[1], lang)
                return True
            channels = store.channels()
            if len(channels) == 1:
                await _activate_trial_on_channel(message, user_id, promo, channels[0].chat_id, lang)
                return True
            rows: list[list[InlineKeyboardButton]] = []
            for ch in channels:
                title, _, _, _ = store.resolve_channel_view(ch, lang)
                rows.append(
                    [
                        make_button(
                            title,
                            callback_data=f"ui:trial:{promo.code}:{ch.chat_id}",
                            emoji_id=ch.icon_emoji_id or ic.DEFAULT_CHANNEL_ICON.id,
                            style="success",
                        )
                    ]
                )
            rows.append([sys_button(store, "back_home", lang, callback_data="ui:home")])
            if message.bot:
                await send_rich_message(
                    message.bot,
                    user_id,
                    tr(lang, "promo_pick_channel", code=html.escape(promo.code), days=promo.value),
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
                )
            return True

        store.set_user_promo(user_id, promo.code)
        store.log_event(user_id, "promo_applied", meta=promo.code)

        # If user entered promo from a specific channel/bundle card, bounce straight back to it!
        if return_to and return_to[0] == "ch":
            ch = store.channel(return_to[1])
            if ch and ch.enabled:
                if message.bot:
                    await send_rich_message(
                        message.bot,
                        user_id,
                        tr(lang, "promo_applied_discount", code=html.escape(promo.code), desc=promo_description(promo, lang)),
                    )
                sub = store.subscription(user_id, ch.chat_id)
                await _show(message, build_channel_view(store, ch, lang, promo, current_sub=sub))
                return True
        if return_to and return_to[0] == "bd":
            bd = store.bundle(return_to[1])
            if bd and bd.enabled:
                if message.bot:
                    await send_rich_message(
                        message.bot,
                        user_id,
                        tr(lang, "promo_applied_discount", code=html.escape(promo.code), desc=promo_description(promo, lang)),
                    )
                await _show(message, build_bundle_view(store, bd, lang, promo))
                return True

        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [sys_button(store, "nav_catalog", lang, callback_data="ui:catalog")],
                [sys_button(store, "back_home", lang, callback_data="ui:home")],
            ]
        )
        if message.bot:
            await send_rich_message(
                message.bot,
                user_id,
                tr(lang, "promo_applied_discount", code=html.escape(promo.code), desc=promo_description(promo, lang)),
                reply_markup=markup,
            )
        return True

    @router.message(Command("start"))
    async def start(message: Message, command: CommandObject, state: FSMContext) -> None:
        await state.clear()
        if not message.from_user:
            return
        u = message.from_user
        utm, raw_referrer_id, promo_arg, direct = _parse_start_arg(command.args)
        # Validate referrer exists in DB so fake ?start=ref_1 links cannot farm welcome discounts.
        valid_referrer_id: int | None = None
        if (
            raw_referrer_id
            and raw_referrer_id != u.id
            and store.get_bool_setting("ref_enabled", True)
            and store.user(raw_referrer_id) is not None
        ):
            valid_referrer_id = raw_referrer_id
        profile, is_new = store.record_user(
            u.id,
            u.username,
            u.first_name,
            language_code=u.language_code,
            utm_source=utm,
            referrer_id=valid_referrer_id,
        )
        lang = profile.lang
        store.log_event(u.id, "start", meta=utm)

        if is_new and valid_referrer_id is not None:
            store.log_event(u.id, "ref_signup", target_id=valid_referrer_id)
            welcome_pct = store.get_int_setting("ref_discount_percent", 10)
            if welcome_pct > 0:
                code = f"REFW{secrets.token_hex(3).upper()}"
                with suppress(ValueError):
                    store.create_promo(code, "percent", welcome_pct, max_uses=1, is_system=True)
                    store.set_user_promo(u.id, code)
                    if message.bot:
                        await send_rich_message(
                            message.bot,
                            u.id,
                            tr(lang, "ref_welcome_applied", percent=welcome_pct),
                        )

        if is_new and owners and store.get_bool_setting("notify_new_user", False) and message.bot:
            uname = f"@{u.username}" if u.username else "без username"
            utm_txt = f" | UTM: <code>{html.escape(utm)}</code>" if utm else ""
            alert_text = (
                f"{ic.USER_ADD} <b>Новый пользователь:</b> {html.escape(u.first_name or '')} ({uname}, <code>{u.id}</code>) "
                f"[{LANGUAGE_NAMES.get(lang, lang)}]{utm_txt}"
            )
            for oid in sorted(owners):
                with suppress(TelegramAPIError):
                    await send_rich_message(message.bot, oid, alert_text)

        if promo_arg:
            await _apply_promo_code(message, u.id, promo_arg, lang)
            return

        if direct:
            kind, tid = direct
            if kind == "ch":
                ch = store.channel(tid)
                if ch and ch.enabled:
                    store.log_event(u.id, "view_channel", target_id=tid)
                    await _show(
                        message,
                        build_channel_view(store, ch, lang, _active_promo(u.id), current_sub=store.subscription(u.id, tid)),
                    )
                    return
            elif kind == "bd":
                bd = store.bundle(tid)
                if bd and bd.enabled:
                    store.log_event(u.id, "view_bundle", target_id=tid)
                    await _show(message, build_bundle_view(store, bd, lang, _active_promo(u.id)))
                    return

        active_cnt = len(store.subscriptions(u.id))
        await _show(message, build_home_view(store, lang, u.first_name or "", active_subs_count=active_cnt))

    @router.message(Command("catalog"))
    async def cmd_catalog(message: Message, state: FSMContext) -> None:
        await state.clear()
        if not message.from_user:
            return
        profile, _ = store.record_user(
            message.from_user.id, message.from_user.username, message.from_user.first_name,
            language_code=message.from_user.language_code,
        )
        store.log_event(message.from_user.id, "catalog")
        await _show(
            message,
            build_catalog_view(
                store, profile.lang, user_id=message.from_user.id, active_promo=_active_promo(message.from_user.id)
            ),
        )

    @router.message(Command("subs"))
    async def cmd_subs(message: Message, state: FSMContext) -> None:
        await state.clear()
        if not message.from_user:
            return
        profile, _ = store.record_user(
            message.from_user.id, message.from_user.username, message.from_user.first_name,
            language_code=message.from_user.language_code,
        )
        subs = store.subscriptions(message.from_user.id)
        await _show(message, build_subscriptions_view(store, subs, profile.lang))

    @router.message(Command("lang"))
    async def cmd_lang(message: Message, state: FSMContext) -> None:
        await state.clear()
        if not message.from_user:
            return
        profile, _ = store.record_user(
            message.from_user.id, message.from_user.username, message.from_user.first_name,
            language_code=message.from_user.language_code,
        )
        await _show(message, build_language_view(store, profile.lang))

    @router.message(Command("help"))
    async def cmd_help(message: Message, state: FSMContext) -> None:
        await state.clear()
        if not message.from_user:
            return
        profile, _ = store.record_user(
            message.from_user.id, message.from_user.username, message.from_user.first_name,
            language_code=message.from_user.language_code,
        )
        await _show(message, build_help_view(store, profile.lang))

    @router.message(F.text.in_({CATALOG, MY_SUBSCRIPTIONS, HELP}))
    async def legacy_reply_buttons(message: Message, state: FSMContext) -> None:
        await state.clear()
        if not message.from_user:
            return
        profile, _ = store.record_user(
            message.from_user.id, message.from_user.username, message.from_user.first_name,
            language_code=message.from_user.language_code,
        )
        lang = profile.lang
        with suppress(TelegramAPIError):
            tmp = await message.answer("…", reply_markup=ReplyKeyboardRemove())
            await tmp.delete()
        if message.text == CATALOG:
            store.log_event(message.from_user.id, "catalog")
            await _show(
                message,
                build_catalog_view(
                    store, lang, user_id=message.from_user.id, active_promo=_active_promo(message.from_user.id)
                ),
            )
        elif message.text == MY_SUBSCRIPTIONS:
            await _show(message, build_subscriptions_view(store, store.subscriptions(message.from_user.id), lang))
        else:
            await _show(message, build_help_view(store, lang))

    # ------------------------------------------------------------------
    # Inline Navigation Callbacks
    # ------------------------------------------------------------------

    @router.callback_query(F.data == "ui:home")
    async def cb_home(query: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        if not query.from_user:
            return
        profile, _ = store.record_user(
            query.from_user.id, query.from_user.username, query.from_user.first_name,
            language_code=query.from_user.language_code,
        )
        await query.answer()
        active_cnt = len(store.subscriptions(query.from_user.id))
        await _show(
            query,
            build_home_view(store, profile.lang, query.from_user.first_name or "", active_subs_count=active_cnt),
        )

    @router.callback_query(F.data.in_({"ui:catalog", "catalog"}))
    async def cb_catalog(query: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        if not query.from_user:
            return
        profile, _ = store.record_user(
            query.from_user.id, query.from_user.username, query.from_user.first_name,
            language_code=query.from_user.language_code,
        )
        store.log_event(query.from_user.id, "catalog")
        await query.answer()
        await _show(
            query,
            build_catalog_view(
                store, profile.lang, user_id=query.from_user.id, active_promo=_active_promo(query.from_user.id)
            ),
        )

    @router.callback_query(F.data.startswith("ui:channel:") | F.data.startswith("channel:"))
    async def cb_channel(query: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        if not query.from_user or not query.data:
            return
        profile, _ = store.record_user(
            query.from_user.id, query.from_user.username, query.from_user.first_name,
            language_code=query.from_user.language_code,
        )
        lang = profile.lang
        try:
            chat_id = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            await query.answer(tr(lang, "invalid_channel"), show_alert=True)
            return
        channel = store.channel(chat_id)
        if not channel or not channel.enabled:
            await query.answer(tr(lang, "channel_unavailable"), show_alert=True)
            return
        store.log_event(query.from_user.id, "view_channel", target_id=chat_id)
        await query.answer()
        sub = store.subscription(query.from_user.id, chat_id)
        await _show(query, build_channel_view(store, channel, lang, _active_promo(query.from_user.id), current_sub=sub))

    @router.callback_query(F.data.startswith("ui:bundle:"))
    async def cb_bundle(query: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        if not query.from_user or not query.data:
            return
        profile, _ = store.record_user(
            query.from_user.id, query.from_user.username, query.from_user.first_name,
            language_code=query.from_user.language_code,
        )
        lang = profile.lang
        try:
            bundle_id = int(query.data.rsplit(":", 1)[1])
        except ValueError:
            await query.answer(tr(lang, "bundle_unavailable"), show_alert=True)
            return
        bundle = store.bundle(bundle_id)
        if not bundle or not bundle.enabled or not bundle.channel_ids:
            await query.answer(tr(lang, "bundle_unavailable"), show_alert=True)
            return
        store.log_event(query.from_user.id, "view_bundle", target_id=bundle_id)
        await query.answer()
        await _show(query, build_bundle_view(store, bundle, lang, _active_promo(query.from_user.id)))

    @router.callback_query(F.data == "ui:subs")
    async def cb_subs(query: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        if not query.from_user:
            return
        profile, _ = store.record_user(
            query.from_user.id, query.from_user.username, query.from_user.first_name,
            language_code=query.from_user.language_code,
        )
        await query.answer()
        subs = store.subscriptions(query.from_user.id)
        await _show(query, build_subscriptions_view(store, subs, profile.lang))

    @router.callback_query(F.data == "ui:help")
    async def cb_help(query: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        if not query.from_user:
            return
        profile, _ = store.record_user(
            query.from_user.id, query.from_user.username, query.from_user.first_name,
            language_code=query.from_user.language_code,
        )
        await query.answer()
        await _show(query, build_help_view(store, profile.lang))

    @router.callback_query(F.data == "ui:ref")
    async def cb_ref(query: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        if not query.from_user:
            return
        profile, _ = store.record_user(
            query.from_user.id, query.from_user.username, query.from_user.first_name,
            language_code=query.from_user.language_code,
        )
        if not store.get_bool_setting("ref_enabled", True):
            await query.answer(tr(profile.lang, "ref_disabled"), show_alert=True)
            return
        await query.answer()
        bot_uname = await _bot_username(query.message.bot if query.message else None)
        await _show(query, build_referral_view(store, query.from_user.id, bot_uname, profile.lang))

    @router.callback_query(F.data == "ui:promo")
    async def cb_promo(query: CallbackQuery, state: FSMContext) -> None:
        if not query.from_user:
            return
        profile, _ = store.record_user(
            query.from_user.id, query.from_user.username, query.from_user.first_name,
            language_code=query.from_user.language_code,
        )
        await state.set_state(UserState.PROMO_CODE)
        await state.update_data(promo_return=None)
        await query.answer()
        await _show(query, build_promo_view(store, query.from_user.id, profile.lang))

    @router.callback_query(F.data.startswith("ui:promo:ch:") | F.data.startswith("ui:promo:bd:"))
    async def cb_promo_from_card(query: CallbackQuery, state: FSMContext) -> None:
        if not query.from_user or not query.data:
            return
        profile, _ = store.record_user(
            query.from_user.id, query.from_user.username, query.from_user.first_name,
            language_code=query.from_user.language_code,
        )
        parts = query.data.split(":", 3)
        try:
            kind, tid = parts[2], int(parts[3])
        except (IndexError, ValueError):
            return
        back_cb = f"ui:channel:{tid}" if kind == "ch" else f"ui:bundle:{tid}"
        await state.set_state(UserState.PROMO_CODE)
        await state.update_data(promo_return=(kind, tid))
        await query.answer()
        await _show(query, build_promo_view(store, query.from_user.id, profile.lang, back_callback=back_cb))

    @router.callback_query(F.data.startswith("ui:promo:clear:"))
    async def cb_promo_clear(query: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        if not query.from_user or not query.data:
            return
        lang = store.user_lang(query.from_user.id, query.from_user.language_code)
        store.set_user_promo(query.from_user.id, None)
        await query.answer(tr(lang, "promo_removed"))
        parts = query.data.split(":")
        try:
            if len(parts) == 5 and parts[3] == "ch":
                ch = store.channel(int(parts[4]))
                if ch:
                    sub = store.subscription(query.from_user.id, ch.chat_id)
                    await _show(query, build_channel_view(store, ch, lang, None, current_sub=sub))
                    return
            elif len(parts) == 5 and parts[3] == "bd":
                bd = store.bundle(int(parts[4]))
                if bd:
                    await _show(query, build_bundle_view(store, bd, lang, None))
                    return
        except ValueError:
            pass
        await _show(query, build_promo_view(store, query.from_user.id, lang))

    @router.message(UserState.PROMO_CODE, F.text, ~F.text.startswith("/"))
    async def promo_code_input(message: Message, state: FSMContext) -> None:
        if not message.from_user or not message.text:
            return
        lang = store.user_lang(message.from_user.id, message.from_user.language_code)
        data = await state.get_data()
        ret = data.get("promo_return")
        ret_tuple = (str(ret[0]), int(ret[1])) if isinstance(ret, (list, tuple)) and len(ret) == 2 else None
        applied = await _apply_promo_code(message, message.from_user.id, message.text.strip(), lang, return_to=ret_tuple)
        if applied:
            await state.clear()

    @router.callback_query(F.data.startswith("ui:trial:"))
    async def cb_trial_pick(query: CallbackQuery) -> None:
        if not query.from_user or not query.data or not isinstance(query.message, Message):
            return
        lang = store.user_lang(query.from_user.id, query.from_user.language_code)
        parts = query.data.split(":", 3)
        if len(parts) != 4:
            await query.answer()
            return
        code, raw_cid = parts[2], parts[3]
        try:
            chat_id = int(raw_cid)
        except ValueError:
            await query.answer(plain_alert(tr(lang, "invalid_channel")), show_alert=True)
            return
        promo, err = store.validate_promo(code, query.from_user.id)
        if err or promo is None or promo.kind != "trial":
            await query.answer(plain_alert(tr(lang, err or "promo_invalid")), show_alert=True)
            return
        await query.answer()
        await _activate_trial_on_channel(query.message, query.from_user.id, promo, chat_id, lang)

    @router.callback_query(F.data == "ui:lang")
    async def cb_lang(query: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        if not query.from_user:
            return
        lang = store.user_lang(query.from_user.id, query.from_user.language_code)
        await query.answer()
        await _show(query, build_language_view(store, lang))

    @router.callback_query(F.data.startswith("ui:setlang:"))
    async def cb_setlang(query: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        if not query.from_user or not query.data:
            return
        new_lang = query.data.rsplit(":", 1)[1]
        if new_lang not in LANGUAGES:
            await query.answer()
            return
        store.set_user_lang(query.from_user.id, new_lang, manual=True)
        await query.answer(plain_alert(tr(new_lang, "lang_saved", lang=LANGUAGE_NAMES[new_lang])))
        active_cnt = len(store.subscriptions(query.from_user.id))
        await _show(
            query,
            build_home_view(store, new_lang, query.from_user.first_name or "", active_subs_count=active_cnt),
        )

    @router.callback_query(F.data.startswith("access:"))
    async def cb_access_link(query: CallbackQuery) -> None:
        if not query.from_user or not query.data:
            return
        lang = store.user_lang(query.from_user.id, query.from_user.language_code)
        try:
            chat_id = int(query.data.split(":", 1)[1])
        except (ValueError, IndexError):
            await query.answer(plain_alert(tr(lang, "invalid_channel")), show_alert=True)
            return
        try:
            link = await access.invite(query.from_user.id, chat_id)
        except (AttributeError, ValueError) as exc:
            await query.answer(plain_alert(str(exc)), show_alert=True)
            return
        await query.answer(tr(lang, "link_ready"))
        ch = store.channel(chat_id)
        title = store.resolve_channel_view(ch, lang)[0] if ch else str(chat_id)
        text, mtype, mfid = resolve_screen(
            store, "access_link", lang, title=html.escape(title), link=link
        )
        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [sys_button(store, "join_channel", lang, url=link)],
                [sys_button(store, "back_home", lang, callback_data="ui:home")],
            ]
        )
        if query.message and query.message.bot:
            await send_rich_message(
                query.message.bot,
                query.from_user.id,
                text,
                media_type=mtype,
                media_file_id=mfid,
                reply_markup=markup,
                disable_web_page_preview=True,
            )

    @router.message(Command("cancel"), StateFilter("*"))
    async def cancel_for_user(message: Message, state: FSMContext) -> None:
        await state.clear()
        if message.from_user:
            lang = store.user_lang(message.from_user.id, message.from_user.language_code)
            await message.answer(tr(lang, "cancelled"))

    return router
