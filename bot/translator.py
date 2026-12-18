"""Async auto-translator with DeepSeek AI (batch JSON), DeepL, and Google Translate fallback.

Preserves Telegram HTML tags, <tg-emoji> custom emojis, and {placeholders}.
"""
from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
from collections.abc import Iterable
from html.parser import HTMLParser

import aiohttp

from .i18n import LANGUAGE_NAMES, LANGUAGES

LOGGER = logging.getLogger(__name__)

# Matches <tg-emoji ...>...</tg-emoji>, any HTML tag <...>, or {placeholder}
_PROTECTED_HTML_RE = re.compile(
    r"<tg-emoji\b[^>]*>.*?</tg-emoji>|<[^>]+>|\{[a-zA-Z0-9_]+\}",
    re.DOTALL,
)
_PROTECTED_PLAIN_RE = re.compile(r"\{[a-zA-Z0-9_]+\}")
_TG_EMOJI_TAG_RE = re.compile(r"<tg-emoji\b[^>]*>.*?</tg-emoji>", re.DOTALL)
_ALLOWED_HTML_TAGS = frozenset(
    {
        "b",
        "strong",
        "i",
        "em",
        "u",
        "ins",
        "s",
        "strike",
        "del",
        "span",
        "tg-spoiler",
        "a",
        "tg-emoji",
        "code",
        "pre",
        "blockquote",
    }
)

_DEEPL_LANGS: dict[str, str] = {
    "ru": "RU",
    "en": "EN-US",
    "es": "ES",
    "de": "DE",
    "fr": "FR",
    "pt": "PT-BR",
    "id": "ID",
    "ar": "AR",
}

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_BIDI_RE = r"[\s\u200b-\u200f\u061c\u202a-\u202e\u2066-\u2069]*"

_CONTEXT_HINTS: dict[str, str] = {
    "screen": (
        "Telegram subscription bot interface screen. Keep tone natural, crisp, and native for Telegram users."
    ),
    "description": (
        "Sales description of a private Telegram channel or VIP bundle. Keep persuasive, clean, native tone."
    ),
    "title": (
        "Short title of a private Telegram channel or VIP bundle (max ~60 chars). Plain text only, no HTML tags."
    ),
    "button": (
        "Short Telegram inline keyboard button label (concise, ideally <= 28 chars). "
        "Plain text only, NO HTML tags, do NOT add extra leading emojis."
    ),
}


def active_translator_name() -> str:
    """Return human-readable name of the currently active translation engine."""
    if os.getenv("DEEPSEEK_API_KEY", "").strip():
        return "DeepSeek AI"
    if os.getenv("DEEPL_API_KEY", "").strip():
        return "DeepL"
    return "Google Translate"


def protect_tokens(text: str, *, is_html: bool = True) -> tuple[str, list[str]]:
    """Replace HTML tags, <tg-emoji>, and {placeholders} with opaque sentinel tokens."""
    tokens: list[str] = []
    pattern = _PROTECTED_HTML_RE if is_html else _PROTECTED_PLAIN_RE

    def _replace(match: re.Match[str]) -> str:
        idx = len(tokens)
        tokens.append(match.group(0))
        return f"ZXQ{idx}ZXQ"

    masked = pattern.sub(_replace, text)
    return masked, tokens


def restore_tokens(text: str, tokens: list[str]) -> str:
    """Restore protected tokens even if a translator altered casing, spacing, bidi marks, or Arabic digits."""
    result = re.sub(
        rf"z{_BIDI_RE}x{_BIDI_RE}q{_BIDI_RE}([0-9٠-٩۰-۹]+){_BIDI_RE}z{_BIDI_RE}x{_BIDI_RE}q",
        lambda m: f"ZXQ{m.group(1).translate(_ARABIC_DIGITS)}ZXQ",
        text,
        flags=re.IGNORECASE,
    )
    for idx, original in enumerate(tokens):
        marker = f"ZXQ{idx}ZXQ"
        result = result.replace(marker, original, 1)
        if marker in result:
            result = result.replace(marker, "")
    return result


class _TelegramHtmlValidator(HTMLParser):
    """Strict checker confirming every HTML tag is allowed by Telegram and properly balanced."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.stack: list[str] = []
        self.valid = True

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t not in _ALLOWED_HTML_TAGS:
            self.valid = False
            return
        self.stack.append(t)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if not self.stack or self.stack[-1] != t:
            self.valid = False
            return
        self.stack.pop()

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.valid = False


def validate_translation(source: str, candidate: str, *, is_html: bool = True) -> bool:
    """Verify an AI translation preserved placeholders, <tg-emoji> tags, and valid Telegram HTML."""
    if not isinstance(candidate, str) or not candidate.strip():
        return False

    src_placeholders = set(_PROTECTED_PLAIN_RE.findall(source))
    cand_placeholders = set(_PROTECTED_PLAIN_RE.findall(candidate))
    if src_placeholders != cand_placeholders:
        return False

    if is_html:
        src_emojis = _TG_EMOJI_TAG_RE.findall(source)
        cand_emojis = _TG_EMOJI_TAG_RE.findall(candidate)
        if sorted(src_emojis) != sorted(cand_emojis):
            return False
        checker = _TelegramHtmlValidator()
        try:
            checker.feed(candidate)
            checker.close()
        except Exception:  # noqa: BLE001
            return False
        if not checker.valid or checker.stack:
            return False
    else:
        # Plain text must not have HTML tags invented if source had none.
        if "<" not in source and "<" in candidate:
            return False
    return True


async def _translate_deepseek_batch(
    session: aiohttp.ClientSession,
    text: str,
    source: str,
    targets: list[str],
    api_key: str,
    *,
    is_html: bool = True,
    context: str = "screen",
) -> dict[str, str]:
    base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip().rstrip("/")
    model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat").strip() or "deepseek-chat"
    url = f"{base_url}/chat/completions"

    target_desc = ", ".join(f'"{code}" ({LANGUAGE_NAMES.get(code, code)})' for code in targets)
    hint = _CONTEXT_HINTS.get(context, _CONTEXT_HINTS["screen"])
    format_rule = (
        "Preserve EVERY Telegram HTML tag (<b>, <i>, <code>, <blockquote>, <a>, etc.) and EVERY "
        '<tg-emoji emoji-id="...">...</tg-emoji> tag VERBATIM (never alter emoji-id, tag names, or structure). '
        "Escape literal &, <, > in translated prose as &amp;, &lt;, &gt;."
        if is_html
        else "Return PLAIN TEXT ONLY: NO HTML tags and NO HTML entities (write '&', NOT '&amp;')."
    )
    system_prompt = (
        "You are a professional localization specialist for a Telegram Stars subscription bot.\n"
        f"Context: {hint}\n"
        "Rules:\n"
        "1. Translate naturally and idiomatically for native speakers (for Arabic use modern standard Arabic with "
        "Arabic comma '،'; for Brazilian Portuguese use natural PT-BR; for Indonesian use natural Bahasa Indonesia).\n"
        "2. Preserve ALL {placeholders} (like {title}, {days}, {stars}, {expires_at}, {greeting_name}) VERBATIM — "
        "never translate, rename, or drop any placeholder.\n"
        f"3. {format_rule}\n"
        "4. Return ONLY a valid JSON object mapping each requested language code to its translated string, "
        "with no markdown fences or commentary."
    )
    user_prompt = (
        f"Source language: {source} ({LANGUAGE_NAMES.get(source, source)})\n"
        f"Target languages: {target_desc}\n\n"
        f"Text to translate:\n{text}"
    )

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    async with session.post(
        url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=45)
    ) as resp:
        resp.raise_for_status()
        data = await resp.json()

    content = str(data["choices"][0]["message"]["content"]).strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.DOTALL).strip()
    parsed = json.loads(content)
    if not isinstance(parsed, dict):
        raise TypeError("DeepSeek returned non-object JSON")

    valid_results: dict[str, str] = {}
    for code in targets:
        raw_val = parsed.get(code)
        if not isinstance(raw_val, str):
            continue
        cleaned = raw_val.strip()
        if not is_html and "&" not in text and "&amp;" in cleaned:
            cleaned = html.unescape(cleaned)
        if validate_translation(text, cleaned, is_html=is_html):
            valid_results[code] = cleaned
        else:
            LOGGER.warning("DeepSeek translation for %s failed validation; will fall back", code)
    return valid_results


async def _translate_google(session: aiohttp.ClientSession, text: str, source: str, target: str) -> str:
    url = "https://translate.googleapis.com/translate_a/single"
    params = {
        "client": "gtx",
        "sl": source,
        "tl": target,
        "dt": "t",
        "q": text,
    }
    async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=15)) as resp:
        resp.raise_for_status()
        data = await resp.json(content_type=None)
    if not isinstance(data, list) or not data or not isinstance(data[0], list):
        raise RuntimeError("Unexpected Google Translate response")
    return "".join(str(part[0]) for part in data[0] if isinstance(part, list) and part and part[0])


async def _translate_deepl(
    session: aiohttp.ClientSession, text: str, source: str, target: str, api_key: str
) -> str:
    host = "api-free.deepl.com" if api_key.endswith(":fx") else "api.deepl.com"
    url = f"https://{host}/v2/translate"
    payload = {
        "text": [text],
        "source_lang": source.upper(),
        "target_lang": _DEEPL_LANGS.get(target, target.upper()),
    }
    headers = {"Authorization": f"DeepL-Auth-Key {api_key}"}
    async with session.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=15)) as resp:
        resp.raise_for_status()
        data = await resp.json()
    return str(data["translations"][0]["text"])


async def _translate_mt(
    session: aiohttp.ClientSession,
    text: str,
    source_lang: str,
    target_lang: str,
    *,
    is_html: bool = True,
) -> str:
    """Fallback machine translation (DeepL if configured, else Google Translate)."""
    masked, tokens = protect_tokens(text, is_html=is_html)
    masked_plain = html.unescape(masked) if is_html else masked
    stripped_content = re.sub(r"ZXQ\d+ZXQ", "", masked_plain).strip()
    if not stripped_content:
        return text

    deepl_key = os.getenv("DEEPL_API_KEY", "").strip()
    if deepl_key:
        translated = await _translate_deepl(session, masked_plain, source_lang, target_lang, deepl_key)
    else:
        translated = await _translate_google(session, masked_plain, source_lang, target_lang)
    prepared = html.escape(translated, quote=False) if is_html else translated
    return restore_tokens(prepared, tokens)


async def translate_text(
    text: str,
    source_lang: str,
    target_lang: str,
    *,
    session: aiohttp.ClientSession | None = None,
    is_html: bool = True,
    context: str = "screen",
) -> str:
    """Translate text preserving HTML tags (when is_html=True), <tg-emoji> tags, and {placeholders}."""
    if not text or not text.strip() or source_lang == target_lang:
        return text
    masked, _ = protect_tokens(text, is_html=is_html)
    stripped_content = re.sub(r"ZXQ\d+ZXQ", "", html.unescape(masked) if is_html else masked).strip()
    if not stripped_content:
        return text

    deepseek_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    owns_session = session is None
    if session is None:
        session = aiohttp.ClientSession()
    try:
        if deepseek_key:
            try:
                batch = await _translate_deepseek_batch(
                    session,
                    text,
                    source_lang,
                    [target_lang],
                    deepseek_key,
                    is_html=is_html,
                    context=context,
                )
                if target_lang in batch:
                    return batch[target_lang]
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning("DeepSeek translation %s -> %s failed, falling back: %s", source_lang, target_lang, exc)
        return await _translate_mt(session, text, source_lang, target_lang, is_html=is_html)
    finally:
        if owns_session:
            await session.close()


async def translate_to_all(
    text: str,
    source_lang: str,
    targets: Iterable[str] | None = None,
    *,
    is_html: bool = True,
    context: str = "screen",
) -> tuple[dict[str, str], list[str]]:
    """Translate text from source_lang into all other supported languages.

    Uses a single DeepSeek AI batch JSON request when DEEPSEEK_API_KEY is configured,
    falling back per-language to DeepL / Google Translate on any error or validation mismatch.
    Returns ``(translations_by_lang, failed_langs)``.
    """
    target_list = [lang for lang in (targets or LANGUAGES) if lang in LANGUAGES and lang != source_lang]
    if not target_list or not text or not text.strip():
        return {}, []

    masked, _ = protect_tokens(text, is_html=is_html)
    stripped_content = re.sub(r"ZXQ\d+ZXQ", "", html.unescape(masked) if is_html else masked).strip()
    if not stripped_content:
        return {lang: text for lang in target_list}, []

    results: dict[str, str] = {}
    failed: list[str] = []
    deepseek_key = os.getenv("DEEPSEEK_API_KEY", "").strip()

    async with aiohttp.ClientSession() as session:
        remaining = list(target_list)
        if deepseek_key:
            try:
                ai_results = await _translate_deepseek_batch(
                    session,
                    text,
                    source_lang,
                    remaining,
                    deepseek_key,
                    is_html=is_html,
                    context=context,
                )
                results.update(ai_results)
                remaining = [lang for lang in remaining if lang not in results]
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning("DeepSeek batch translation failed, falling back to MT: %s", exc)

        if remaining:
            async def _one(lang: str) -> None:
                try:
                    results[lang] = await _translate_mt(
                        session, text, source_lang, lang, is_html=is_html
                    )
                except Exception as exc:  # noqa: BLE001
                    LOGGER.warning("Translation %s -> %s failed: %s", source_lang, lang, exc)
                    failed.append(lang)

            await asyncio.gather(*(_one(lang) for lang in remaining))

    return results, failed
