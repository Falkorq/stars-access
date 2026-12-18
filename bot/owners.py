"""Helpers for parsing and normalizing single or multiple bot owner Telegram IDs."""
from __future__ import annotations

import re
from collections.abc import Iterable

OwnerSpec = int | Iterable[int] | None
_SEP_RE = re.compile(r"[\s,;]+")


def normalize_owner_ids(owners: OwnerSpec) -> frozenset[int]:
    """Convert an int, iterable of ints, or None into a frozenset of positive Telegram user IDs."""
    if owners is None:
        return frozenset()
    if isinstance(owners, int):
        return frozenset({owners}) if owners > 0 else frozenset()
    result: set[int] = set()
    for item in owners:
        val = int(item)
        if val > 0:
            result.add(val)
    return frozenset(result)


def parse_owner_ids(*raw_values: str | None) -> frozenset[int]:
    """Parse one or more env strings (comma, space, or semicolon separated positive ints)."""
    result: set[int] = set()
    for raw in raw_values:
        if not raw:
            continue
        for token in _SEP_RE.split(raw.strip()):
            if not token:
                continue
            try:
                val = int(token)
            except ValueError as exc:
                raise RuntimeError(
                    f"Некорректный ID владельца в .env: {token!r}. Укажите целые числа через запятую."
                ) from exc
            if val <= 0:
                raise RuntimeError(
                    f"ID владельца в .env должен быть положительным числом, получено: {val}"
                )
            result.add(val)
    return frozenset(result)
