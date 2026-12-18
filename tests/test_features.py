from __future__ import annotations

import csv
import io
import shutil
import sqlite3
import time
from pathlib import Path

import pytest
from aiogram.types import Message, MessageEntity

from bot.analytics import (
    export_payments_csv,
    export_users_csv,
    funnel_data,
    overview_data,
    render_funnel,
    render_languages,
    render_overview,
    render_products,
    render_promo_stats,
    render_utm_and_referrals,
)
from bot.i18n import (
    BUTTON_KEYS,
    DEFAULT_BUTTONS,
    DEFAULT_SCREENS,
    LANGUAGES,
    SCREEN_KEYS,
    STRINGS,
    format_date,
    normalize_lang,
    safe_format,
)
from bot.rich import (
    extract_button_label_and_emoji,
    extract_html,
    make_button,
    strip_custom_emojis_from_markup,
    strip_tg_emoji_tags,
)
from bot.store import Store
from bot.translator import protect_tokens, restore_tokens
from bot.ui import (
    build_bundle_view,
    build_catalog_view,
    build_channel_view,
    build_help_view,
    build_home_view,
    build_language_view,
    build_promo_view,
    build_referral_view,
    build_screen_preview,
    build_subscriptions_view,
)
from bot.user import _parse_start_arg


def _assert_markup_callback_lengths(markup) -> None:
    if not markup:
        return
    for row in markup.inline_keyboard:
        for btn in row:
            if btn.callback_data is not None:
                assert len(btn.callback_data.encode("utf-8")) <= 64, f"Too long: {btn.callback_data}"


def test_all_eight_languages_have_complete_defaults() -> None:
    from bot.i18n import DEFAULT_LANG

    assert DEFAULT_LANG == "en"
    assert LANGUAGES == ("en", "ru", "es", "de", "fr", "pt", "id", "ar")
    en_keys = set(STRINGS["en"].keys())
    for lang in LANGUAGES:
        assert set(DEFAULT_SCREENS[lang].keys()) == set(SCREEN_KEYS)
        assert set(DEFAULT_BUTTONS[lang].keys()) == set(BUTTON_KEYS)
        assert set(STRINGS[lang].keys()) == en_keys


def test_normalize_lang_and_safe_format() -> None:
    assert normalize_lang("ru-RU") == "ru"
    assert normalize_lang("es-419") == "es"
    assert normalize_lang("de-CH") == "de"
    assert normalize_lang("fr-CA") == "fr"
    assert normalize_lang("pt-BR") == "pt"
    assert normalize_lang("en-GB") == "en"
    assert normalize_lang("id-ID") == "id"
    assert normalize_lang("in") == "id"
    assert normalize_lang("ar-SA") == "ar"
    assert normalize_lang("ar-EG") == "ar"
    assert normalize_lang("uk") == "ru"
    assert normalize_lang(None) == "en"
    assert normalize_lang("") == "en"
    assert normalize_lang("ja") == "en"
    assert normalize_lang("tr") == "en"
    assert normalize_lang(None, default="de") == "de"

    assert safe_format("Hello {name} and {missing}!", name="Alex") == "Hello Alex and {missing}!"
    assert safe_format("Broken { brace {name}", name="Alex") == "Broken { brace Alex"
    assert "UTC" in format_date(1_700_000_000, "ru")
    assert format_date(1_700_000_000, "en").startswith("2023-11-14")
    assert format_date(1_700_000_000, "ar").startswith("2023-11-14")
    assert format_date(1_700_000_000, "id").startswith("14.11.2023")


def test_rich_custom_emoji_and_button_styles() -> None:
    msg = Message.model_construct(
        text="🔥 VIP Каталог",
        entities=[MessageEntity(type="custom_emoji", offset=0, length=2, custom_emoji_id="5368324170671202286")],
    )
    html_out = extract_html(msg)
    assert '<tg-emoji emoji-id="5368324170671202286">🔥</tg-emoji>' in html_out
    assert strip_tg_emoji_tags(html_out) == "🔥 VIP Каталог"

    label, emoji_id = extract_button_label_and_emoji(msg)
    assert label == "VIP Каталог"
    assert emoji_id == "5368324170671202286"

    btn = make_button("Buy", callback_data="buy:ch:1:30", emoji_id="5368324170671202286", style="success")
    assert btn.icon_custom_emoji_id == "5368324170671202286"
    assert btn.style == "success"

    from aiogram.types import InlineKeyboardMarkup

    stripped = strip_custom_emojis_from_markup(InlineKeyboardMarkup(inline_keyboard=[[btn]]))
    assert stripped is not None
    assert stripped.inline_keyboard[0][0].icon_custom_emoji_id is None
    assert stripped.inline_keyboard[0][0].style == "success"


def test_translator_token_protection_roundtrip() -> None:
    original = '<b>Привет</b> <tg-emoji emoji-id="5368324170671202286">🔥</tg-emoji> {first_name}, до {expires_at}!'
    masked, tokens = protect_tokens(original)
    assert "<tg-emoji" not in masked
    assert "{first_name}" not in masked
    assert "<b>" not in masked
    # Simulate translator altering case and adding spaces inside sentinel tokens
    mangled = masked.replace("ZXQ0ZXQ", "zxq 0 zxq").replace("ZXQ2ZXQ", "Zxq2zxq")
    restored = restore_tokens(mangled, tokens)
    assert restored == original


def test_legacy_sqlite_migration_is_nondestructive(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy.sqlite3"
    conn = sqlite3.connect(db_file)
    conn.executescript(
        """
        CREATE TABLE channels (
            chat_id INTEGER PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
            prices_json TEXT NOT NULL DEFAULT '{}', enabled INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL
        );
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE users (user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT, last_seen INTEGER NOT NULL);
        CREATE TABLE subscriptions (user_id INTEGER NOT NULL, chat_id INTEGER NOT NULL, expires_at INTEGER NOT NULL, reminded_for INTEGER, PRIMARY KEY (user_id, chat_id));
        CREATE TABLE payments (telegram_charge_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, chat_id INTEGER NOT NULL, days INTEGER NOT NULL, stars INTEGER NOT NULL, paid_at INTEGER NOT NULL, expires_at INTEGER NOT NULL);
        CREATE TABLE orders (payload TEXT PRIMARY KEY, user_id INTEGER NOT NULL, chat_id INTEGER NOT NULL, days INTEGER NOT NULL, stars INTEGER NOT NULL, created_at INTEGER NOT NULL);
        INSERT INTO channels VALUES (-100999, 'Legacy VIP', 'Desc', '{"30": 150}', 1, 1700000000);
        INSERT INTO settings VALUES ('banner', 'AgACLegacyPhotoId');
        INSERT INTO users VALUES (42, 'alice', 'Alice', 1700000100);
        INSERT INTO subscriptions VALUES (42, -100999, 2000000000, NULL);
        INSERT INTO payments VALUES ('chg_1', 42, -100999, 30, 150, 1700000200, 2000000000);
        """
    )
    conn.commit()
    conn.close()

    store = Store(db_file)
    ch = store.channel(-100999)
    assert ch is not None and ch.title == "Legacy VIP" and ch.prices == {30: 150}
    u = store.user(42)
    assert u is not None and u.username == "alice" and u.created_at == 1700000100
    assert store.subscription(42, -100999) is not None
    assert store.stats()["stars"] == 150
    # Legacy banner migrated into catalog screen media
    cat_ru = store.screen("catalog", "ru")
    assert cat_ru is not None and cat_ru.media_type == "photo" and cat_ru.media_file_id == "AgACLegacyPhotoId"
    store.close()


def test_real_workspace_db_migration_on_copy(tmp_path: Path) -> None:
    real_db = Path(__file__).resolve().parent.parent / "data" / "bot.sqlite3"
    if not real_db.exists():
        pytest.skip("No local SQLite DB")
    copy_db = tmp_path / "bot_copy.sqlite3"
    shutil.copy2(real_db, copy_db)
    store = Store(copy_db)
    assert len(store.channels(include_hidden=True)) >= 1
    assert store.stats()["payments"] >= 1
    assert "Обзор статистики" in render_overview(store, "all")
    store.close()


def test_store_bundles_promos_referrals_and_analytics() -> None:
    store = Store(":memory:")
    now = int(time.time())

    # Add two channels with 6-lang localization
    store.add_channel(-1001, "Signals")
    store.update_channel(-1001, description="Base", prices={7: 50, 30: 150}, enabled=True, icon_emoji_id="5368324170671202286", button_style="primary")
    store.set_channel_locale(-1001, "es", title="Señales", description="<b>VIP</b> señales", media_type="photo", media_file_id="ph_es")
    store.copy_channel_media_to_all(-1001, "es")
    assert store.resolve_channel_view(store.channel(-1001), "es") == ("Señales", "<b>VIP</b> señales", "photo", "ph_es")
    assert store.resolve_channel_view(store.channel(-1001), "de")[2:] == ("photo", "ph_es")

    store.add_channel(-1002, "News")
    store.update_channel(-1002, prices={30: 100}, enabled=True)

    # Create a VIP bundle containing both channels
    bd = store.add_bundle("All Access VIP", [-1001, -1002])
    store.update_bundle(bd.id, prices={30: 200}, enabled=True)
    store.set_bundle_locale(bd.id, "fr", title="Accès VIP", description="Toutes les chaînes")
    assert store.resolve_bundle_view(store.bundle(bd.id), "fr")[0] == "Accès VIP"

    # Users, UTM, referrals
    u1, is_new1 = store.record_user(100, "bob", "Bob", language_code="ru", utm_source="tg_ads")
    assert is_new1 and u1.lang == "ru"
    u2, is_new2 = store.record_user(200, "clara", "Clara", language_code="es-ES", referrer_id=100)
    assert is_new2 and u2.lang == "es" and u2.referrer_id == 100

    # Funnel events
    for uid in (100, 200):
        store.log_event(uid, "start", now=now)
        store.log_event(uid, "catalog", now=now)
    store.log_event(100, "view_channel", target_id=-1001, now=now)
    store.log_event(100, "checkout", target_id=-1001, now=now)
    store.log_event(100, "paid", target_id=-1001, now=now)
    store.log_event(100, "joined", target_id=-1001, now=now)

    # Promo codes
    p_pct = store.create_promo("SALE20", "percent", 20, max_uses=5)
    assert store.apply_discount(150, p_pct) == (120, 30)
    p_full = store.create_promo("FREE100", "percent", 100, max_uses=1)
    assert store.apply_discount(150, p_full) == (0, 150)

    promo_ok, err = store.validate_promo("SALE20", 100)
    assert promo_ok is not None and err is None

    # Activate channel sub + bundle sub
    store.activate_subscription(
        user_id=100, chat_id=-1001, days=30, stars=120, telegram_charge_id="c1",
        now=now, promo_code="SALE20", discount_stars=30,
    )
    store.redeem_promo("SALE20", 100)
    # Same user cannot reuse SALE20
    assert store.validate_promo("SALE20", 100)[1] == "promo_already_used"

    subs_b = store.activate_bundle_subscription(
        user_id=200, bundle_id=bd.id, days=30, stars=200, telegram_charge_id="c2", now=now
    )
    assert len(subs_b) == 2
    store.mark_referral_rewarded(200, 7, "days")
    assert store.referral_stats(100) == {"invited": 1, "buyers": 1, "earned_days": 7}

    # Analytics & CSV
    ov = overview_data(store, "30d", now=now)
    assert ov["net_stars"] == 320
    assert ov["discounts_stars"] == 30
    assert ov["active_subscribers"] == 2
    f_steps = {k: cnt for k, _, cnt in funnel_data(store, "30d", now=now)}
    assert f_steps["start"] == 2 and f_steps["paid"] == 1 and f_steps["joined"] == 1

    # Refund c1
    store.mark_payment_refunded("c1", now=now)
    ov_after = overview_data(store, "30d", now=now)
    assert ov_after["net_stars"] == 200 and ov_after["refund_stars"] == 120

    assert "Воронка" in render_funnel(store, "30d", now=now)
    assert "Каналы" in render_products(store, "all", now=now)
    assert "Русский" in render_languages(store, "all", now=now)
    assert "tg_ads" in render_utm_and_referrals(store, "all", now=now)
    assert "SALE20" in render_promo_stats(store, "all", now=now)

    pay_csv = export_payments_csv(store).decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(pay_csv)))
    assert len(rows) == 3  # header + 2 payments
    usr_csv = export_users_csv(store, now=now).decode("utf-8-sig")
    u_rows = list(csv.reader(io.StringIO(usr_csv)))
    assert len(u_rows) == 3  # header + 2 users

    # Segments
    assert set(store.segment_user_ids("all", now=now)) == {100, 200}
    assert store.segment_user_ids("lang", "es", now=now) == [200]
    assert store.segment_user_ids("channel", "-1002", now=now) == [200]
    store.close()


def test_ui_views_custom_buttons_links_and_callback_lengths() -> None:
    store = Store(":memory:")
    store.add_channel(-100555, "Alpha Club")
    store.update_channel(-100555, description="Private alpha", prices={30: 100}, enabled=True)
    bd = store.add_bundle("VIP Bundle", [-100555])
    store.update_bundle(bd.id, prices={30: 150}, enabled=True)
    store.record_user(77, "tester", "Tester", language_code="de")
    store.grant_manual_access(77, -100555, 10)
    promo = store.create_promo("DEAL10", "percent", 10)
    store.set_screen_text("home", "de", '<b>Custom Hallo {first_name}</b> <tg-emoji emoji-id="5368324170671202286">⭐</tg-emoji>')
    store.set_button("nav_catalog", "de", text="Katalog VIP", emoji_id="5368324170671202286", style="success")
    store.add_screen_link("home", "de", "Support", "https://t.me/support", style="primary")

    home = build_home_view(store, "de", "Tester")
    assert "Custom Hallo Tester" in home.text
    assert home.markup.inline_keyboard[0][0].text == "Katalog VIP"
    assert home.markup.inline_keyboard[0][0].icon_custom_emoji_id == "5368324170671202286"
    assert home.markup.inline_keyboard[-1][0].url == "https://t.me/support"
    _assert_markup_callback_lengths(home.markup)

    subs_view = build_subscriptions_view(store, store.subscriptions(77), "de")
    # Bug fix check: button uses real channel title, NOT raw -100555
    assert "Alpha Club" in subs_view.markup.inline_keyboard[0][0].text
    assert "-100555" not in subs_view.markup.inline_keyboard[0][0].text
    _assert_markup_callback_lengths(subs_view.markup)

    ch_view = build_channel_view(store, store.channel(-100555), "de", promo)
    assert "90 ⭐" in ch_view.markup.inline_keyboard[0][0].text
    _assert_markup_callback_lengths(ch_view.markup)

    bd_view = build_bundle_view(store, store.bundle(bd.id), "de", promo)
    assert "135 ⭐" in bd_view.markup.inline_keyboard[0][0].text
    _assert_markup_callback_lengths(bd_view.markup)

    ref_view = build_referral_view(store, 77, "my_stars_bot", "de")
    assert "https://t.me/my_stars_bot?start=ref_77" in ref_view.text
    assert ref_view.markup.inline_keyboard[0][0].copy_text.text == "https://t.me/my_stars_bot?start=ref_77"
    _assert_markup_callback_lengths(ref_view.markup)

    for view in (
        build_catalog_view(store, "de"),
        build_help_view(store, "de"),
        build_promo_view(store, 77, "de"),
        build_language_view(store, "de"),
    ):
        _assert_markup_callback_lengths(view.markup)

    for skey in SCREEN_KEYS:
        for lang in LANGUAGES:
            pv = build_screen_preview(store, skey, lang)
            assert pv.text
            _assert_markup_callback_lengths(pv.markup)

    store.close()


def test_start_deep_link_parser() -> None:
    assert _parse_start_arg("ref_12345") == ("ref", 12345, None, None)
    assert _parse_start_arg("promo_vip20") == ("promo_vip20", None, "VIP20", None)
    assert _parse_start_arg("ch_-100123") == (None, None, None, ("ch", -100123))
    assert _parse_start_arg("bd_7") == (None, None, None, ("bd", 7))
    assert _parse_start_arg("youtube_campaign") == ("youtube_campaign", None, None, None)
    assert _parse_start_arg(None) == (None, None, None, None)


def test_full_dispatcher_wiring() -> None:
    from types import SimpleNamespace

    from aiogram import Dispatcher

    from bot.access import Access
    from bot.admin import build_admin_router
    from bot.payments import build_payment_router
    from bot.user import build_user_router

    store = Store(":memory:")
    access = Access(SimpleNamespace(), store, 1)
    dp = Dispatcher()
    dp.include_router(access.router)
    dp.include_router(build_payment_router(store, access, 1))
    dp.include_router(build_admin_router(1, store, access))
    dp.include_router(build_user_router(store, access, 1))
    used = set(dp.resolve_used_update_types())
    assert {"message", "callback_query", "pre_checkout_query", "chat_join_request"}.issubset(used)
    store.close()


def test_tg_android_icons_theme_and_ux_polish() -> None:
    from bot import icons as ic
    from bot.admin import _panel_keyboard
    from bot.admin_custom import _buttons_list_keyboard, _screens_list_keyboard
    from bot.admin_ops import _settings_view, _stats_keyboard
    from bot.i18n import SCREEN_ICONS_ADMIN
    from bot.ui import resolve_button

    # Every system button and screen has a curated TgAndroidIcons icon
    assert set(ic.DEFAULT_BUTTON_ICONS.keys()) == set(BUTTON_KEYS)
    assert set(SCREEN_ICONS_ADMIN.keys()) == set(SCREEN_KEYS)
    for icon in ic.DEFAULT_BUTTON_ICONS.values():
        assert icon.id.isdigit() and len(icon.id) >= 15
        assert f'emoji-id="{icon.id}"' in icon.html

    # Default buttons have no duplicate leading standard emojis (since icon_custom_emoji_id is set)
    for lang in LANGUAGES:
        for key, label in DEFAULT_BUTTONS[lang].items():
            assert not label.startswith(("📚", "👤", "🎟", "🤝", "❓", "🌐", "🏠", "◀️", "🔗", "🔄", "📋", "📤", "✖️")), (
                f"Duplicate leading emoji on {lang}.{key}: {label}"
            )

    store = Store(":memory:")
    store.add_channel(-100777, "Pro Signals")
    store.update_channel(-100777, description="Top alpha", prices={7: 50, 30: 150}, enabled=True)
    store.record_user(50, "u50", "", language_code="ru")
    sub = store.grant_manual_access(50, -100777, 15)

    # Empty first_name should not leave a dangling comma
    home_anon = build_home_view(store, "ru", "", active_subs_count=2)
    assert "Добро пожаловать!" in home_anon.text
    assert "Добро пожаловать, !" not in home_anon.text
    assert "· 2" in home_anon.markup.inline_keyboard[1][0].text
    assert home_anon.markup.inline_keyboard[0][0].icon_custom_emoji_id == ic.SHOP.id

    # Catalog shows starting price + owned checkmark + default TgAndroidIcons icon
    cat = build_catalog_view(store, "ru", user_id=50)
    ch_btn = cat.markup.inline_keyboard[0][0]
    assert ch_btn.text == "✓ Pro Signals · от 50 ⭐"
    assert ch_btn.icon_custom_emoji_id == ic.CHANNEL.id

    # Channel card shows active sub banner + "Enter promo code" button when no promo active
    ch_card = build_channel_view(store, store.channel(-100777), "ru", None, current_sub=sub)
    assert "подписка активна" in ch_card.text
    assert any(
        btn.callback_data == "ui:promo:ch:-100777"
        for row in ch_card.markup.inline_keyboard
        for btn in row
    )

    # My Subscriptions shows 2 buttons per sub: link + renew
    subs_v = build_subscriptions_view(store, [sub], "ru")
    assert len(subs_v.markup.inline_keyboard[0]) == 2
    assert subs_v.markup.inline_keyboard[0][0].callback_data == "access:-100777"
    assert subs_v.markup.inline_keyboard[0][1].callback_data == "ui:channel:-100777"
    assert "ост." in subs_v.text

    # Clearing button emoji explicitly stays cleared; resetting restores TgAndroidIcons default
    store.set_button("nav_catalog", "ru", emoji_id="")
    assert resolve_button(store, "nav_catalog", "ru")[1] is None
    store.reset_button("nav_catalog", "ru")
    assert resolve_button(store, "nav_catalog", "ru")[1] == ic.SHOP.id

    # Admin keyboards are well-formed with icons and <= 64-byte callback_data
    for kb in (
        _panel_keyboard(store),
        _screens_list_keyboard(store),
        _buttons_list_keyboard(store),
        _stats_keyboard("ov", "30d"),
        _settings_view(store)[1],
    ):
        _assert_markup_callback_lengths(kb)
        assert any(btn.icon_custom_emoji_id for row in kb.inline_keyboard for btn in row)

    store.close()


def test_store_tx_rolls_back_on_error() -> None:
    store = Store(":memory:")
    with pytest.raises(RuntimeError, match="boom"), store._tx() as conn:
        conn.execute("INSERT INTO settings (key, value) VALUES ('tx_test', '1')")
        raise RuntimeError("boom")
    assert store.get_setting("tx_test") is None
    store.close()


def test_promo_ascii_system_and_atomic_redeem() -> None:
    store = Store(":memory:")
    with pytest.raises(ValueError):
        store.create_promo("СКИДКА20", "percent", 20)

    user_p = store.create_promo("SPRING25", "percent", 25, max_uses=1)
    multi_p = store.create_promo("MULTI10", "percent", 10, max_uses=5)
    sys_p = store.create_promo("REFW123", "percent", 10, max_uses=1, is_system=True)
    assert {p.code for p in store.promos()} == {user_p.code, multi_p.code}
    assert len(store.promos(include_system=True)) == 3
    assert store.system_promos_count() == 1
    assert sys_p.is_system is True

    # 1-use promo: first succeeds, second hits promo_exhausted
    redeemed, err = store.try_redeem_promo("SPRING25", 101)
    assert redeemed is not None and err is None
    assert store.promo("SPRING25").used_count == 1
    redeemed2, err2 = store.try_redeem_promo("SPRING25", 102)
    assert redeemed2 is None and err2 == "promo_exhausted"

    # Multi-use promo: same user cannot redeem twice (promo_already_used)
    r_m1, e_m1 = store.try_redeem_promo("MULTI10", 101)
    assert r_m1 is not None and e_m1 is None
    r_m2, e_m2 = store.try_redeem_promo("MULTI10", 101)
    assert r_m2 is None and e_m2 == "promo_already_used"
    store.close()


def test_payment_rowid_stability_for_refunds() -> None:
    store = Store(":memory:")
    store.add_channel(-1001, "Alpha")
    store.activate_subscription(
        user_id=50, chat_id=-1001, days=30, stars=100, telegram_charge_id="chg_old", now=1000
    )
    first_list = store.user_payments_with_rowid(50)
    assert len(first_list) == 1
    old_rowid, old_pay = first_list[0]
    assert old_pay.telegram_charge_id == "chg_old"

    # A newer payment arrives before owner clicks refund on the older button
    store.activate_subscription(
        user_id=50, chat_id=-1001, days=30, stars=200, telegram_charge_id="chg_new", now=2000
    )
    resolved = store.payment_by_rowid(old_rowid)
    assert resolved is not None
    assert resolved.telegram_charge_id == "chg_old"
    assert resolved.stars == 100
    store.close()


def test_rich_visible_len_whitespace_and_style_stripping() -> None:
    from aiogram.types import InlineKeyboardMarkup

    from bot.rich import strip_html_tags, visible_len

    # Raw HTML > 1024 bytes due to custom emoji tags, but visible text is short
    rich_text = ('<tg-emoji emoji-id="5368324170671202286">⭐</tg-emoji> ' * 25) + "<b>VIP</b>"
    assert len(rich_text) > 1024
    assert visible_len(rich_text) < 100
    assert strip_html_tags(rich_text).endswith("VIP")

    # Leading whitespace before custom emoji should not duplicate fallback emoji
    msg = Message.model_construct(
        text="  🔥 VIP Access",
        entities=[MessageEntity(type="custom_emoji", offset=2, length=2, custom_emoji_id="5368324170671202286")],
    )
    label, emoji_id = extract_button_label_and_emoji(msg)
    assert label == "VIP Access"
    assert emoji_id == "5368324170671202286"

    btn = make_button("Buy", callback_data="buy:ch:1:30", emoji_id="5368324170671202286", style="success")
    stripped_all = strip_custom_emojis_from_markup(InlineKeyboardMarkup(inline_keyboard=[[btn]]), strip_style=True)
    assert stripped_all is not None
    assert stripped_all.inline_keyboard[0][0].icon_custom_emoji_id is None
    assert stripped_all.inline_keyboard[0][0].style is None


def test_screen_editor_html_is_balanced_across_all_screens() -> None:
    from html.parser import HTMLParser

    from bot.admin_custom import _screen_editor_view

    class _TagBalanceChecker(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.stack: list[str] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            self.stack.append(tag)

        def handle_endtag(self, tag: str) -> None:
            assert self.stack and self.stack[-1] == tag, f"Mismatched </{tag}> with stack {self.stack}"
            self.stack.pop()

    store = Store(":memory:")
    # Also test a very long HTML screen (> 600 chars with nested tags)
    store.set_screen_text(
        "help",
        "ru",
        '<b>Заголовок</b> <blockquote>' + ('<tg-emoji emoji-id="5368324170671202286">⭐</tg-emoji> Текст ' * 30) + "</blockquote>",
    )
    for skey in SCREEN_KEYS:
        for lang in LANGUAGES:
            text, _ = _screen_editor_view(store, skey, lang)
            checker = _TagBalanceChecker()
            checker.feed(text)
            assert checker.stack == [], f"Unclosed tags in {skey}:{lang}: {checker.stack}"
    store.close()


def test_translator_escapes_special_html_chars(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from bot import translator

    async def _fake_google(_session, text: str, _source_lang: str, _target_lang: str) -> str:
        return text.replace("Terms", "Terms & <Conditions>")

    monkeypatch.setattr(translator, "_translate_google", _fake_google)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("DEEPL_API_KEY", raising=False)

    src = '<b>Terms</b> <tg-emoji emoji-id="5368324170671202286">⭐</tg-emoji>'
    out = asyncio.run(translator.translate_text(src, "en", "es"))
    assert "<b>Terms &amp; &lt;Conditions&gt;</b>" in out
    assert '<tg-emoji emoji-id="5368324170671202286">⭐</tg-emoji>' in out


def test_csv_formula_neutralization() -> None:
    store = Store(":memory:")
    store.add_channel(-100999, "Alpha")
    store.record_user(10, "bob", "=CMD|' /C calc'!A0", utm_source="+evil")
    store.activate_subscription(
        user_id=10, chat_id=-100999, days=30, stars=100, telegram_charge_id="c_csv", now=1_700_000_000
    )
    u_rows = list(csv.reader(io.StringIO(export_users_csv(store).decode("utf-8-sig"))))
    assert u_rows[1][2] == "'=CMD|' /C calc'!A0"
    assert u_rows[1][5] == "'+evil"

    p_rows = list(csv.reader(io.StringIO(export_payments_csv(store).decode("utf-8-sig"))))
    # Negative channel chat_id stays numeric without quote prefix
    assert p_rows[1][4] == "-100999"
    store.close()


def test_multiple_owners_parsing_guards_and_notifications() -> None:
    import asyncio
    from types import SimpleNamespace

    from bot.access import Access
    from bot.admin import _is_owner_callback, _is_owner_private, build_admin_router
    from bot.owners import normalize_owner_ids, parse_owner_ids
    from bot.payments import _notify_owner_sale, build_payment_router
    from bot.user import build_user_router

    assert parse_owner_ids("111, 222;333 444") == frozenset({111, 222, 333, 444})
    assert parse_owner_ids("111,222", "222,555") == frozenset({111, 222, 555})
    assert parse_owner_ids("", None) == frozenset()
    with pytest.raises(RuntimeError):
        parse_owner_ids("111,abc")
    with pytest.raises(RuntimeError):
        parse_owner_ids("-5")

    assert normalize_owner_ids(42) == frozenset({42})
    assert normalize_owner_ids([10, 20, 10]) == frozenset({10, 20})

    owners = frozenset({101, 202})
    private_chat = SimpleNamespace(type="private")
    assert _is_owner_private(SimpleNamespace(from_user=SimpleNamespace(id=101), chat=private_chat), owners)
    assert _is_owner_private(SimpleNamespace(from_user=SimpleNamespace(id=202), chat=private_chat), owners)
    assert not _is_owner_private(SimpleNamespace(from_user=SimpleNamespace(id=303), chat=private_chat), owners)
    assert _is_owner_callback(
        SimpleNamespace(from_user=SimpleNamespace(id=202), message=SimpleNamespace(chat=private_chat)), owners
    )
    assert not _is_owner_callback(
        SimpleNamespace(from_user=SimpleNamespace(id=303), message=SimpleNamespace(chat=private_chat)), owners
    )

    # Access never kicks any configured owner
    store = Store(":memory:")
    sent_to: list[int] = []

    class _MockBot:
        async def send_message(self, chat_id, text, **kwargs):
            sent_to.append(int(chat_id))
            return SimpleNamespace()

    bot = _MockBot()
    access = Access(bot, store, owners)
    assert asyncio.run(access.revoke_member(101, -1001)) is False
    assert asyncio.run(access.revoke_member(202, -1001)) is False

    # Sale notification reaches all configured owners
    asyncio.run(
        _notify_owner_sale(
            bot,
            store,
            owners,
            buyer_id=777,
            buyer_name="Buyer",
            buyer_username="buyer",
            product_title="VIP",
            days=30,
            stars=150,
            discount_stars=0,
            promo_code=None,
            is_renewal=False,
        )
    )
    assert sent_to == [101, 202]

    # Routers build cleanly with a set of owners
    assert build_admin_router(owners, store, access).name == "admin"
    assert build_payment_router(store, access, owners).name == "payments"
    assert build_user_router(store, access, owners).name == "user"
    store.close()


def test_qa_regressions_plain_translate_rtl_and_malformed_start(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from bot import translator
    from bot.i18n import LANGUAGE_NAMES, tr
    from bot.rich import plain_alert

    # Positional-only tr() allows lang=... kwarg (manual language switch)
    assert LANGUAGE_NAMES["ar"] in tr("ar", "lang_saved", lang=LANGUAGE_NAMES["ar"])
    assert LANGUAGE_NAMES["id"] in tr("id", "lang_saved", lang=LANGUAGE_NAMES["id"])

    # plain_alert strips <tg-emoji> and caps at 200 chars
    alert = plain_alert(tr("en", "promo_invalid"))
    assert "<tg-emoji" not in alert and "Promo code not found" in alert
    assert len(plain_alert("<b>" + ("x" * 300) + "</b>")) == 200

    # Malformed double-hyphen /start ch_--123 does not raise ValueError
    assert _parse_start_arg("ch_--123") == ("ch_--123", None, None, None)

    # Translator plain mode keeps & < > unescaped; restore_tokens handles Arabic digits + duplicates
    async def _fake_google(_session, text: str, _src: str, _dst: str) -> str:
        return text.replace("Support", "Support & <Help>")

    monkeypatch.setattr(translator, "_translate_google", _fake_google)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("DEEPL_API_KEY", raising=False)
    assert asyncio.run(translator.translate_text("Support", "en", "id", is_html=False)) == "Support & <Help>"
    assert restore_tokens("zxq ٠ zxq \u2068zxq۰zxq\u2069", ["<b>Hi</b>"]) == "<b>Hi</b> \u2068\u2069"


def test_deepseek_batch_validation_and_per_lang_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from bot import translator

    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("DEEPL_API_KEY", raising=False)
    assert translator.active_translator_name() == "Google Translate"
    monkeypatch.setenv("DEEPL_API_KEY", "dl_key")
    assert translator.active_translator_name() == "DeepL"
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    assert translator.active_translator_name() == "DeepSeek AI"

    src = '<b>Welcome{greeting_name}!</b> <tg-emoji emoji-id="5368324170671202286">⭐</tg-emoji>'
    assert translator.validate_translation(
        src, '<b>مرحباً{greeting_name}!</b> <tg-emoji emoji-id="5368324170671202286">⭐</tg-emoji>', is_html=True
    )
    # Reject missing placeholder, altered emoji-id, unclosed tag, or disallowed tag
    assert not translator.validate_translation(
        src, '<b>مرحباً!</b> <tg-emoji emoji-id="5368324170671202286">⭐</tg-emoji>', is_html=True
    )
    assert not translator.validate_translation(
        src, '<b>مرحباً{greeting_name}!</b> <tg-emoji emoji-id="999">⭐</tg-emoji>', is_html=True
    )
    assert not translator.validate_translation(
        src, '<b>مرحباً{greeting_name}! <tg-emoji emoji-id="5368324170671202286">⭐</tg-emoji>', is_html=True
    )
    assert not translator.validate_translation("Catalog", "<b>Catalog</b>", is_html=False)

    # Partial batch: DeepSeek returns valid 'id', omits 'ar' (simulating failed validation) -> 'ar' falls back to Google!
    async def _fake_deepseek(_session, _text, _source, _targets, _key, **_kw):
        return {
            "id": '<b>Selamat datang{greeting_name}!</b> <tg-emoji emoji-id="5368324170671202286">⭐</tg-emoji>'
        }

    google_called: list[str] = []

    async def _fake_google(_session, text: str, _src: str, dst: str) -> str:
        google_called.append(dst)
        return text.replace("Welcome", "مرحباً")

    monkeypatch.delenv("DEEPL_API_KEY", raising=False)
    monkeypatch.setattr(translator, "_translate_deepseek_batch", _fake_deepseek)
    monkeypatch.setattr(translator, "_translate_google", _fake_google)

    res, failed = asyncio.run(translator.translate_to_all(src, "en", targets=("id", "ar"), is_html=True))
    assert failed == []
    assert "Selamat datang{greeting_name}!" in res["id"]
    assert "مرحباً{greeting_name}!" in res["ar"]
    assert google_called == ["ar"]

    # Full DeepSeek outage -> falls back cleanly for all targets
    async def _broken_deepseek(*_a, **_kw):
        raise RuntimeError("HTTP 503")

    google_called.clear()
    monkeypatch.setattr(translator, "_translate_deepseek_batch", _broken_deepseek)
    res2, failed2 = asyncio.run(translator.translate_to_all(src, "en", targets=("id", "ar"), is_html=True))
    assert failed2 == []
    assert set(res2.keys()) == {"id", "ar"}
    assert set(google_called) == {"id", "ar"}
