from __future__ import annotations

from types import SimpleNamespace

import pytest

from bot.admin import (
    AdminState,
    _channel_text,
    _extract_forwarded_channel,
    _is_owner_private,
    _parse_tariffs,
    build_admin_router,
)
from bot.store import Channel, Store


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

