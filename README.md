# Stars Access

Telegram subscription bot for private channels and VIP bundles sold via **Telegram Stars (`XTR`)**. Built with `aiogram 3.34` (Bot API 9.4), `SQLite` (WAL mode), multi-language localization across 8 languages, and **DeepSeek API** batch auto-translation.

## Highlights

- **Native inline UX (no Mini App required):** Single-message navigation with seamless text/photo/video/GIF switching, Bot API 9.4 colored inline buttons (`primary` / `success` / `danger`), and custom premium emojis (`<tg-emoji>` / `icon_custom_emoji_id`) with automatic graceful fallback.
- **8 languages with English default:** `EN`, `RU`, `ES`, `DE`, `FR`, `PT`, `ID`, and `AR` (RTL-aware). Auto-detected from Telegram's `language_code` with manual switcher and localized bot command menus.
- **Per-screen & per-button customization (`/admin`):** Edit all 18 customer screens (HTML, premium emojis, per-language media, custom URL links, live preview) and 17 system buttons directly inside Telegram.
- **AI batch auto-translation:** Translates screens, channel cards, VIP bundles, and button labels into all 7 remaining languages in a single JSON request via **DeepSeek API**, with strict HTML / `<tg-emoji>` / `{placeholder}` validation and per-language fallback to DeepL or Google Translate.
- **Automated private channel access:** Short-lived, per-user join-request invite links (15 min TTL), automatic join-request approval/decline, 24h expiry reminders, and automatic removal when plans expire.
- **Monetization & retention:**
  - Single channels & multi-channel **VIP bundles**
  - **Promo codes:** percentage discounts, fixed Stars discounts, 100%-free atomic redemptions, and free trials (scoped globally, per channel, or per bundle)
  - **Referral program** (`?start=ref_<id>`): 1-tap copy link, welcome discount for invitees, bonus days or personal trial code for referrers
  - **Automated win-back nudges:** abandoned-checkout reminders and expired-subscriber comeback offers with optional auto-applied personal discount codes and anti-spam cooldowns
- **Operations & analytics:**
  - Multi-owner support (`OWNER_IDS`) with real-time sale, new-user, and refund alerts
  - Multi-tab analytics (`today / 7d / 30d / all`): revenue (Stars + USD), conversion funnel, products/tariffs, languages, UTM/referrals, promo stats, plus UTF-8 BOM CSV exports (with formula neutralization)
  - Subscriber management, manual access grants/revokes, and Telegram Stars refunds (`refundStarPayment`) using stable SQLite `rowid` references
  - Segmented broadcasts (`all`, `active`, `expired`, `non_buyers`, by language, by channel) with media, URL buttons, flood backoff, and blocked-user tracking
  - **WAL-safe online SQLite backups** (`connection.backup()` + gzip) delivered on schedule or on demand directly to owners' Telegram chats with rolling local retention

## Project Structure

```text
main.py                 # Entrypoint, polling, background sweep & automation loop
bot/
  access.py             # Join-request invite links, approval, expiry sweep & reminders
  admin.py              # Owner panel: channels & VIP bundles CRUD + 8-lang localization
  admin_custom.py       # Screen, media, URL link, button & emoji customizer
  admin_ops.py          # Stats, CSV export, subscribers, refunds, promos, broadcasts, nudges, backups
  analytics.py          # Financial, funnel, language, UTM & promo queries + CSV exporters
  automation.py         # Abandoned-checkout & win-back nudges + online SQLite owner backups
  i18n.py               # 8-language screens, buttons, system strings & locale normalization
  icons.py              # Curated Telegram custom emoji icon set
  owners.py             # Multi-owner ID parsing & normalization
  payments.py           # Telegram Stars checkout, pre-checkout, idempotency & referral rewards
  rich.py               # HTML/media/button helpers with Bot API fallback
  store.py              # Thread-safe SQLite WAL persistence & non-destructive migrations
  translator.py         # DeepSeek AI batch translator + DeepL / Google Translate fallback
  ui.py                 # Screen view builders & live previews
  user.py               # Customer inline menus, deep links, promo entry & language switcher
tests/
  test_access.py        # Invite links & join-request handling
  test_admin.py         # Admin guards, tariff parsing & channel views
  test_automation.py    # Win-back nudges, deduplication & gzipped SQLite backup integrity
  test_e2e_admin_security.py  # Full Dispatcher E2E admin workflows & multi-owner isolation
  test_e2e_user_payments.py   # Full Dispatcher E2E customer flows across all 8 languages
  test_features.py      # Migrations, atomic transactions, i18n, translator & CSV regressions
```

## Quick Start

Requires **Python 3.12+**.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
```

Configure `.env`:

| Variable | Required | Description |
| --- | :---: | --- |
| `BOT_TOKEN` | Yes | Telegram bot token from `@BotFather` |
| `OWNER_IDS` | Yes | Comma-separated numeric Telegram IDs of owners (`OWNER_ID` also supported) |
| `DATABASE_PATH` | No | SQLite file path (default: `data/bot.sqlite3`) |
| `DEEPSEEK_API_KEY` | No | Enables 1-call batch AI translation via DeepSeek (`deepseek-chat`) |
| `DEEPL_API_KEY` | No | Optional DeepL fallback (otherwise uses free Google Translate) |
| `LOG_LEVEL` | No | Python logging level (default: `INFO`) |

Run the bot:

```bash
python main.py
```

## Testing & Linting

```bash
pip install -r requirements-dev.txt
ruff check .
pytest -q
```

Test suite covers **98 unit and full-Dispatcher E2E tests** across all 8 languages, Telegram Stars payments, atomic promo races, multi-owner isolation, win-back nudges, and SQLite backup decompression/integrity.
