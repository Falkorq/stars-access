from __future__ import annotations

from types import SimpleNamespace

import pytest

from bot import icons as ic
from bot.admin import (
    AdminState,
    _bundle_keyboard,
    _bundle_text,
    _channel_keyboard,
    _channel_text,
    _extract_forwarded_channel,
    _is_owner_private,
    _parse_tariffs,
    build_admin_router,
    bundle_deep_link,
    channel_deep_link,
)
from bot.store import Bundle, Channel, Store
from bot.user import _parse_start_arg


def test_parse_tariffs_accepts_multiple_terms() -> None:
    assert _parse_tariffs("7=50, 30=150") == {7: 50, 30: 150}


@pytest.mark.parametrize(
    "value",
    ["", "7", "0=10", "3651=10", "7=0", "7=10001", "7=10,7=20"],
)
def test_parse_tariffs_rejects_invalid_input(value: str) -> None:
    with pytest.raises(ValueError):
        _parse_tariffs(value)


def test_forwarded_channel_origin_is_extracted() -> None:
    message = SimpleNamespace(
        forward_origin=SimpleNamespace(
            chat=SimpleNamespace(id=-100123, type="channel", title="Private")
        ),
        forward_from_chat=None,
        sender_chat=None,
    )
    assert _extract_forwarded_channel(message) == (-100123, "Private")


def test_owner_check_requires_private_chat() -> None:
    owner = SimpleNamespace(id=42)
    assert _is_owner_private(SimpleNamespace(from_user=owner, chat=SimpleNamespace(type="private")), 42)
    assert not _is_owner_private(SimpleNamespace(from_user=owner, chat=SimpleNamespace(type="channel")), 42)
    assert not _is_owner_private(SimpleNamespace(from_user=SimpleNamespace(id=43), chat=SimpleNamespace(type="private")), 42)


def test_admin_router_is_built_with_owner_guard() -> None:
    store = Store(":memory:")
    router = build_admin_router(42, store)
    assert router.name == "admin"
    # The panel must contain no channels before the owner adds one.
    assert "Каналов: 0" in __import__("bot.admin", fromlist=["_panel_text"])._panel_text(store)


def test_channel_text_shows_status_and_terms() -> None:
    channel = Channel(
        chat_id=-1001,
        title="Private",
        description="Only for subscribers",
        prices={7: 50, 30: 150},
        enabled=True,
    )
    result = _channel_text(channel)
    assert "Private" in result
    assert "🟢 продаётся" in result
    assert "7 дн. — 50 ⭐" in result


def test_admin_states_have_expected_steps() -> None:
    assert AdminState.ADD_CHANNEL.state.endswith(":ADD_CHANNEL")
    assert AdminState.TARIFFS.state.endswith(":TARIFFS")


def test_deep_link_helpers_and_parse_roundtrip() -> None:
    ch_link = channel_deep_link("@StarsAccessBot", -1001234567890)
    assert ch_link == "https://t.me/StarsAccessBot?start=ch_-1001234567890"
    assert _parse_start_arg(ch_link.split("?start=", 1)[1]) == (None, None, None, ("ch", -1001234567890))

    bd_link = bundle_deep_link("  StarsAccessBot  ", 7)
    assert bd_link == "https://t.me/StarsAccessBot?start=bd_7"
    assert _parse_start_arg(bd_link.split("?start=", 1)[1]) == (None, None, None, ("bd", 7))

    for bad in (None, "", "   ", "@", "ab", "bad user", "evil/path", "<script>"):
        assert channel_deep_link(bad, -1001) == ""
        assert bundle_deep_link(bad, 1) == ""


def test_channel_and_bundle_cards_render_copyable_deep_link() -> None:
    store = Store(":memory:")
    store.add_channel(-100777, "Private Alpha")
    store.update_channel(-100777, prices={30: 150}, enabled=True)
    ch = store.channel(-100777)
    assert ch is not None

    expected_ch_link = "https://t.me/DemoStarsBot?start=ch_-100777"
    text_with = _channel_text(ch, store, bot_username="DemoStarsBot")
    assert f"<code>{expected_ch_link}</code>" in text_with
    kb_with = _channel_keyboard(ch, bot_username="DemoStarsBot")
    copy_btns = [b for row in kb_with.inline_keyboard for b in row if b.copy_text is not None]
    assert len(copy_btns) == 1
    assert copy_btns[0].copy_text.text == expected_ch_link
    assert copy_btns[0].icon_custom_emoji_id == ic.COPY.id

    text_without = _channel_text(ch, store)
    assert "Ссылка:" not in text_without
    kb_without = _channel_keyboard(ch)
    assert not any(b.copy_text is not None for row in kb_without.inline_keyboard for b in row)

    bd = store.add_bundle("VIP Pack")
    assert isinstance(bd, Bundle)
    expected_bd_link = f"https://t.me/DemoStarsBot?start=bd_{bd.id}"
    bd_text_with = _bundle_text(bd, store, bot_username="@DemoStarsBot")
    assert f"<code>{expected_bd_link}</code>" in bd_text_with
    bd_kb_with = _bundle_keyboard(bd, bot_username="@DemoStarsBot")
    bd_copy_btns = [b for row in bd_kb_with.inline_keyboard for b in row if b.copy_text is not None]
    assert len(bd_copy_btns) == 1
    assert bd_copy_btns[0].copy_text.text == expected_bd_link
    assert bd_copy_btns[0].icon_custom_emoji_id == ic.COPY.id

    bd_text_without = _bundle_text(bd, store)
    assert "Ссылка:" not in bd_text_without
    bd_kb_without = _bundle_keyboard(bd)
    assert not any(b.copy_text is not None for row in bd_kb_without.inline_keyboard for b in row)


