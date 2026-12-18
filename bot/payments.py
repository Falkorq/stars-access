"""Telegram Stars checkout, bundle purchases, promo discounts, referrals, and owner alerts."""
from __future__ import annotations

import html
import logging
import secrets
from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)

from . import icons as ic
from .access import Access
from .i18n import format_date, tr
from .owners import OwnerSpec, normalize_owner_ids
from .rich import plain_alert, send_rich_message
from .store import Store
from .ui import resolve_screen, sys_button

LOGGER = logging.getLogger(__name__)


async def _grant_referral_reward(bot: Bot, store: Store, buyer_id: int) -> None:
    """Award bonus days or a personal trial promo to the buyer's referrer on first purchase."""
    if not store.get_bool_setting("ref_enabled", True):
        return
    ref = store.referral_for_invitee(buyer_id)
    if not ref or ref.get("rewarded_at") is not None:
        return
    reward_days = store.get_int_setting("ref_reward_days", 7)
    if reward_days <= 0:
        return

    referrer_id = int(ref["referrer_id"])
    ref_lang = store.user_lang(referrer_id)
    target_cid = store.get_int_setting("ref_target_channel_id", 0)
    channel = store.channel(target_cid) if target_cid else None
    if channel is None:
        existing_subs = store.subscriptions(referrer_id)
        if existing_subs:
            channel = store.channel(existing_subs[0].chat_id)

    if channel is not None:
        sub = store.grant_manual_access(referrer_id, channel.chat_id, reward_days, source="referral")
        store.mark_referral_rewarded(buyer_id, reward_days, "days")
        store.log_event(referrer_id, "ref_reward", target_id=channel.chat_id, meta=str(reward_days))
        title, _, _, _ = store.resolve_channel_view(channel, ref_lang)
        with suppress(TelegramAPIError):
            await send_rich_message(
                bot,
                referrer_id,
                tr(
                    ref_lang,
                    "ref_reward_received",
                    days=reward_days,
                    title=html.escape(title),
                    expires_at=format_date(sub.expires_at, ref_lang),
                ),
            )
    else:
        code = f"REF{secrets.token_hex(3).upper()}"
        try:
            store.create_promo(code, "trial", reward_days, max_uses=1, is_system=True)
            store.mark_referral_rewarded(buyer_id, reward_days, "promo")
            store.log_event(referrer_id, "ref_reward", meta=code)
            with suppress(TelegramAPIError):
                await send_rich_message(
                    bot,
                    referrer_id,
                    tr(ref_lang, "ref_reward_promo_received", days=reward_days, code=code),
                )
        except ValueError:
            pass


async def _notify_owner_sale(
    bot: Bot,
    store: Store,
    owner_ids: OwnerSpec,
    *,
    buyer_id: int,
    buyer_name: str,
    buyer_username: str | None,
    product_title: str,
    days: int,
    stars: int,
    discount_stars: int,
    promo_code: str | None,
    is_renewal: bool,
) -> None:
    owners = normalize_owner_ids(owner_ids)
    if not owners or not store.get_bool_setting("notify_purchase", True):
        return
    profile = store.user(buyer_id)
    uname = f"@{buyer_username}" if buyer_username else "без username"
    badge = f"{ic.RENEW} <b>Продление подписки</b>" if is_renewal else f"{ic.MONEY} <b>Новая покупка</b>"
    promo_line = f"\n{ic.TAG} Промокод: <code>{html.escape(promo_code)}</code> (-{discount_stars} ⭐)" if promo_code else ""
    utm_line = f"\n{ic.NETWORK} Источник: <code>{html.escape(profile.utm_source)}</code>" if profile and profile.utm_source else ""
    text = (
        f"{badge}\n\n"
        f"<blockquote>"
        f"{ic.USER} Покупатель: {html.escape(buyer_name)} ({uname}, <code>{buyer_id}</code>)\n"
        f"{ic.LAYERS} Продукт: <b>{html.escape(product_title)}</b>\n"
        f"{ic.CALENDAR} Срок: <b>{days} дн.</b>\n"
        f"{ic.STAR} Сумма: <b>{stars} ⭐</b>"
        f"{promo_line}{utm_line}"
        f"</blockquote>"
    )
    for oid in sorted(owners):
        with suppress(TelegramAPIError):
            await send_rich_message(bot, oid, text)


async def _deliver_purchase(
    bot: Bot,
    store: Store,
    access: Access,
    owner_ids: OwnerSpec,
    *,
    user_id: int,
    buyer_name: str,
    buyer_username: str | None,
    chat_id: int,
    bundle_id: int | None,
    days: int,
    stars: int,
    discount_stars: int,
    promo_code: str | None,
    charge_id: str,
    order_payload: str | None,
    lang: str,
) -> None:
    # Idempotency guard: if Telegram re-delivers the same charge_id, do not double-process.
    if store.payment(charge_id) is not None:
        return

    prior_payments = len(store.user_payments(user_id, limit=1))
    is_renewal = prior_payments > 0
    action_rows: list[list[InlineKeyboardButton]] = []

    if bundle_id is not None:
        bundle = store.bundle(bundle_id)
        if not bundle:
            raise ValueError(tr(lang, "bundle_unavailable"))
        product_title, _, _, _ = store.resolve_bundle_view(bundle, lang)
        subs = store.activate_bundle_subscription(
            user_id=user_id,
            bundle_id=bundle_id,
            days=days,
            stars=stars,
            telegram_charge_id=charge_id,
            promo_code=promo_code,
            discount_stars=discount_stars,
            order_payload=order_payload,
        )
        max_exp = max((s.expires_at for s in subs), default=0)
        link_lines: list[str] = []
        for s in subs:
            ch = store.channel(s.chat_id)
            ctitle = store.resolve_channel_view(ch, lang)[0] if ch else str(s.chat_id)
            try:
                inv = await access.invite(user_id, s.chat_id)
                link_lines.append(f"• <b>{html.escape(ctitle)}</b>: {inv}")
                action_rows.append(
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
                link_lines.append(f"• <b>{html.escape(ctitle)}</b>: ({html.escape(str(exc))})")
        links_block = "\n".join(link_lines)
        target_id = bundle_id
    else:
        channel = store.channel(chat_id)
        if not channel:
            raise ValueError(tr(lang, "channel_unavailable"))
        product_title, _, _, _ = store.resolve_channel_view(channel, lang)
        sub = store.activate_subscription(
            user_id=user_id,
            chat_id=chat_id,
            days=days,
            stars=stars,
            telegram_charge_id=charge_id,
            promo_code=promo_code,
            discount_stars=discount_stars,
            order_payload=order_payload,
        )
        max_exp = sub.expires_at
        try:
            inv = await access.invite(user_id, chat_id)
            links_block = inv
            action_rows.append([sys_button(store, "join_channel", lang, url=inv)])
        except Exception as exc:  # noqa: BLE001
            links_block = f"({html.escape(str(exc))})"
        target_id = chat_id

    if promo_code:
        store.redeem_promo(promo_code, user_id, order_payload)

    store.log_event(user_id, "paid", target_id=target_id, meta=f"{days}:{stars}")

    text, mtype, mfid = resolve_screen(
        store,
        "payment_success",
        lang,
        title=html.escape(product_title),
        expires_at=format_date(max_exp, lang),
        links=links_block,
        days=days,
        stars=stars,
    )
    action_rows.append([sys_button(store, "back_home", lang, callback_data="ui:home")])
    markup = InlineKeyboardMarkup(inline_keyboard=action_rows)
    await send_rich_message(
        bot,
        user_id,
        text,
        media_type=mtype,
        media_file_id=mfid,
        reply_markup=markup,
        disable_web_page_preview=True,
    )
    await _grant_referral_reward(bot, store, user_id)
    await _notify_owner_sale(
        bot,
        store,
        owner_ids,
        buyer_id=user_id,
        buyer_name=buyer_name,
        buyer_username=buyer_username,
        product_title=product_title,
        days=days,
        stars=stars,
        discount_stars=discount_stars,
        promo_code=promo_code,
        is_renewal=is_renewal,
    )


def build_payment_router(store: Store, access: Access, owner_id: OwnerSpec = 0) -> Router:
    router = Router(name="payments")
    owners = normalize_owner_ids(owner_id)

    @router.callback_query(F.data.startswith("buy:"))
    async def buy(query: CallbackQuery) -> None:
        if not query.message or not query.from_user or not query.data:
            return
        uid = query.from_user.id
        lang = store.user_lang(uid, query.from_user.language_code)
        parts = query.data.split(":")
        bundle_id: int | None = None
        chat_id = 0
        try:
            if len(parts) == 4 and parts[1] == "ch":
                chat_id, days = int(parts[2]), int(parts[3])
            elif len(parts) == 4 and parts[1] == "bd":
                bundle_id, days = int(parts[2]), int(parts[3])
            elif len(parts) == 3:
                chat_id, days = int(parts[1]), int(parts[2])
            else:
                raise ValueError
        except ValueError:
            await query.answer(tr(lang, "invalid_tariff"), show_alert=True)
            return

        if bundle_id is not None:
            bundle = store.bundle(bundle_id)
            base_stars = bundle.prices.get(days) if bundle and bundle.enabled and bundle.channel_ids else None
            if base_stars is None or bundle is None:
                await query.answer(tr(lang, "tariff_unavailable"), show_alert=True)
                return
            item_title, _, _, _ = store.resolve_bundle_view(bundle, lang)
            target_type, target_id = "bundle", bundle_id
        else:
            channel = store.channel(chat_id)
            base_stars = channel.prices.get(days) if channel and channel.enabled else None
            if base_stars is None or channel is None:
                await query.answer(tr(lang, "tariff_unavailable"), show_alert=True)
                return
            item_title, _, _, _ = store.resolve_channel_view(channel, lang)
            target_type, target_id = "channel", chat_id

        promo_code: str | None = None
        final_stars = base_stars
        discount_stars = 0
        profile = store.user(uid)
        if profile and profile.active_promo:
            promo, err = store.validate_promo(
                profile.active_promo, uid, target_type=target_type, target_id=target_id
            )
            if err and err != "promo_wrong_target":
                store.set_user_promo(uid, None)
                await query.answer(plain_alert(tr(lang, err)), show_alert=True)
                return
            if promo and not err and promo.kind in {"percent", "stars"}:
                final_stars, discount_stars = store.apply_discount(base_stars, promo)
                if discount_stars > 0:
                    promo_code = promo.code

        if final_stars == 0 and promo_code:
            # Atomically consume the promo BEFORE activating free access to prevent double-tap races.
            redeemed_promo, redeem_err = store.try_redeem_promo(
                promo_code, uid, target_type=target_type, target_id=target_id
            )
            if redeem_err or redeemed_promo is None:
                await query.answer(plain_alert(tr(lang, redeem_err or "promo_invalid")), show_alert=True)
                return
            await query.answer(tr(lang, "free_activated"), show_alert=False)
            charge_id = f"promo:{uid}:{target_id}:{secrets.token_hex(6)}"
            bot = query.message.bot
            if bot:
                try:
                    await _deliver_purchase(
                        bot,
                        store,
                        access,
                        owners,
                        user_id=uid,
                        buyer_name=query.from_user.first_name or str(uid),
                        buyer_username=query.from_user.username,
                        chat_id=chat_id,
                        bundle_id=bundle_id,
                        days=days,
                        stars=0,
                        discount_stars=discount_stars,
                        promo_code=promo_code,
                        charge_id=charge_id,
                        order_payload=None,
                        lang=lang,
                    )
                except (ValueError, TelegramBadRequest) as exc:
                    await send_rich_message(
                        bot, uid, tr(lang, "payment_link_failed", error=html.escape(str(exc)))
                    )
            return

        payload = f"st:{target_type[0]}:{uid}:{target_id}:{days}:{secrets.token_urlsafe(6)}"
        store.create_order(
            payload,
            uid,
            chat_id,
            days,
            final_stars,
            bundle_id=bundle_id,
            promo_code=promo_code,
            discount_stars=discount_stars,
        )
        store.log_event(uid, "checkout", target_id=target_id, meta=f"{days}:{final_stars}")
        await query.answer()
        try:
            await query.message.answer_invoice(
                title=tr(lang, "invoice_title", title=item_title)[:32],
                description=tr(lang, "invoice_desc", days=days)[:255],
                payload=payload,
                currency="XTR",
                prices=[LabeledPrice(label=tr(lang, "invoice_label", days=days), amount=final_stars)],
                provider_token="",
            )
        except TelegramBadRequest as exc:
            LOGGER.warning("send_invoice failed: %s", exc)
            await query.message.answer(tr(lang, "invoice_failed"))

    @router.pre_checkout_query()
    async def pre_checkout(query: PreCheckoutQuery) -> None:
        uid = query.from_user.id
        lang = store.user_lang(uid, query.from_user.language_code)
        order = store.order(query.invoice_payload)
        valid = False
        if order and order["user_id"] == uid and query.currency == "XTR" and query.total_amount == order["stars"]:
            if order["bundle_id"] is not None:
                bundle = store.bundle(order["bundle_id"])
                base = bundle.prices.get(order["days"]) if bundle and bundle.enabled and bundle.channel_ids else None
                target_type, target_id = "bundle", order["bundle_id"]
            else:
                channel = store.channel(order["chat_id"])
                base = channel.prices.get(order["days"]) if channel and channel.enabled else None
                target_type, target_id = "channel", order["chat_id"]
            if base is not None:
                if order["promo_code"]:
                    promo, err = store.validate_promo(
                        order["promo_code"], uid, target_type=target_type, target_id=target_id
                    )
                    if promo and not err:
                        expected, _ = store.apply_discount(base, promo)
                        valid = expected == order["stars"]
                else:
                    valid = base == order["stars"]
        await query.answer(ok=valid, error_message=None if valid else tr(lang, "tariff_unavailable"))

    @router.message(F.successful_payment)
    async def successful_payment(message: Message) -> None:
        payment = message.successful_payment
        if not payment or not message.from_user or not message.bot:
            return
        uid = message.from_user.id
        lang = store.user_lang(uid, message.from_user.language_code)
        order = store.order(payment.invoice_payload)
        if (
            not order
            or order["user_id"] != uid
            or payment.currency != "XTR"
            or payment.total_amount != order["stars"]
        ):
            await message.answer(tr(lang, "payment_verify_failed"))
            return
        try:
            await _deliver_purchase(
                message.bot,
                store,
                access,
                owners,
                user_id=uid,
                buyer_name=message.from_user.first_name or str(uid),
                buyer_username=message.from_user.username,
                chat_id=order["chat_id"],
                bundle_id=order["bundle_id"],
                days=order["days"],
                stars=order["stars"],
                discount_stars=order["discount_stars"],
                promo_code=order["promo_code"],
                charge_id=payment.telegram_payment_charge_id,
                order_payload=payment.invoice_payload,
                lang=lang,
            )
        except (ValueError, TelegramBadRequest) as exc:
            await send_rich_message(
                message.bot, uid, tr(lang, "payment_link_failed", error=html.escape(str(exc)))
            )

    return router
