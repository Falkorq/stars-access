<div align="center">

<p>
  <b>English</b> · <a href="README.ru.md">Русский</a>
</p>

<h1>Stars Access</h1>

**Private Telegram channels → Telegram Stars, automated.**

Paid channel subscriptions and VIP bundles with native inline UX, 8 languages
powered by DeepSeek AI batch translation, win-back nudges, and WAL-safe backups.

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![aiogram](https://img.shields.io/badge/aiogram-3.34-2CA5E0?style=flat-square&logo=telegram&logoColor=white)](https://docs.aiogram.dev/)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?style=flat-square&logo=docker&logoColor=white)](compose.yaml)
[![Tests](https://img.shields.io/badge/tests-98_passed-2ea44f?style=flat-square)](#tests)
[![Quality](https://img.shields.io/badge/quality-clean-2ea44f?style=flat-square)](#tests)
[![License](https://img.shields.io/badge/license-MIT-2ea44f?style=flat-square)](LICENSE)

<img src="docs/preview/overview.png" alt="Stars Access UI showcase: customer VIP bundle, /admin panel, 8 languages, win-back and WAL backups" width="820" />

<sub>Native Telegram inline interface · Bot API 9.4 colored buttons &amp; custom emoji · 1440×860</sub>

</div>

> [!NOTE]
> Stars Access is self-hosted and supports multiple owners (`OWNER_IDS`) and
> unlimited private channels or VIP bundles. It runs on Python 3.12, aiogram 3,
> SQLite WAL, and Docker — no external database or message queue required.

## Contents

- [What it does](#what-it-does)
- [Owner control panel](#owner-control-panel)
- [How access and payments work](#how-access-and-payments-work)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Commands and deep links](#commands-and-deep-links)
- [Configuration](#configuration)
- [Reliability and safety](#reliability-and-safety)
- [Tests](#tests)
- [Project layout](#project-layout)
- [License](#license)

## What it does

| Capability | What it gives you |
|---|---|
| **Telegram Stars (`XTR`)** | Native in-chat checkout for single private channels and multi-channel **VIP bundles**, with `pre_checkout_query` verification, idempotent delivery, and one-tap refunds (`refundStarPayment`). |
| **Native inline UX** | Single-message navigation (zero Mini App load time), smooth text ↔ photo/video/GIF transitions, Bot API 9.4 colored buttons (`primary` / `success` / `danger`), and `TgAndroidIcons` custom emojis with automatic fallback. |
| **8 languages (EN default)** | Built-in `EN`, `RU`, `ES`, `DE`, `FR`, `PT`, `ID`, and RTL `AR`. Auto-detected from Telegram `language_code` (falling back to English), manual switcher, and localized bot slash commands. |
| **DeepSeek AI translation** | One-click batch JSON translation of screens, channel cards, VIP bundles, and buttons into all 7 other languages — with strict HTML / `<tg-emoji>` / `{placeholder}` validation and automatic per-language fallback to DeepL or Google Translate. |
| **Automated access control** | Short-lived, per-user join-request invite links (15-minute TTL), automatic join-request approval/decline, 24-hour expiry reminders, and automatic removal when a plan ends. |
| **Promo codes & referrals** | Percentage discounts, fixed Stars discounts, 100%-free atomic redemptions, free trials (global, channel, or bundle scope), and `?start=ref_<id>` referrals with invitee welcome discounts and referrer rewards. |
| **Automated win-back** | Configurable nudges for abandoned checkouts (default 2h) and expired subscribers (default 3d) with optional auto-issued personal 1-use promo codes, per-user cooldowns, and 30-day conversion tracking. |
| **Analytics & CSV export** | Multi-tab dashboard (`today` / `7d` / `30d` / `all`) covering Stars & USD revenue, conversion funnel, products/tariffs, languages, UTM/referrals, promo codes, plus formula-safe UTF-8 BOM CSV exports. |
| **WAL-safe owner backups** | Consistent online SQLite snapshots (`connection.backup()` → `.sqlite3.gz`) delivered automatically to every owner's DM on schedule or on demand, plus 7-copy rolling local retention. |

## Owner control panel

Send `/admin` in a private chat from any Telegram account listed in `OWNER_IDS`.
The panel is strictly owner-only and keeps every management workflow inside
Telegram:

- **Channels & VIP bundles:** Add private channels by forwarding a channel post
  or sending `-100...` ID, verify bot admin permissions (`can_invite_users` +
  `can_restrict_members`), configure tariffs, localize titles/descriptions/covers
  across 8 languages, and preview cards live.
- **Screen & button customizer:** Customize all **18 screens** (HTML + premium
  emoji + per-language photo/video/GIF + custom URL buttons) and **17 system
  buttons** (label, custom emoji icon, Bot API 9.4 color style) with 1-click AI
  translation.
- **Subscribers & refunds:** Look up any user by numeric ID or `@username`,
  manually grant/extend/revoke access (with instant kick), or issue Stars
  refunds pinned to immutable SQLite `rowid`s.
- **Segmented broadcasts:** Send text, photo, video, GIF, premium emoji, and URL
  buttons to `all`, `active`, `expired`, `non_buyers`, a specific language, or a
  specific channel with flood backoff and automatic `is_blocked` tracking.
- **Win-back & DB backups:** Toggle abandoned-checkout and expired-subscriber
  nudges, adjust delays and bonus discounts, trigger an instant backup to your
  DM or all owners, and check 30-day recovery stats.

> [!TIP]
> Custom premium emoji in text and on buttons require Telegram Premium on the
> bot owner account (or a Fragment collectible username). If Telegram rejects
> them, `bot/rich.py` transparently falls back to clean standard emoji without
> dropping messages. Test live in `/admin → Settings → Test Premium Emoji`.

## How access and payments work

```text
/start ─▶ catalog ─▶ card (+ promo) ─▶ Stars invoice (XTR) ─▶ pre_checkout ─▶ paid
                                                                                │
   24h reminder ◀── active sub ◀── auto-approve join request ◀── 15m link ◀────┘
        │
     expired ─▶ auto-kick ─▶ +3d win-back nudge (-10% personal code)
```

| Event | What happens |
|---|---|
| **Checkout (`buy:*`)** | Validates plan & promo, creates a `pending` order, and opens a Telegram Stars (`XTR`) invoice. If a promo covers 100%, atomically consumes the code via `try_redeem_promo()` and grants access immediately. |
| **Pre-checkout** | Re-verifies order ownership, currency (`XTR`), amount, enabled status, non-empty bundle channels, and promo validity before Telegram charges Stars. |
| **Successful payment** | Idempotent by `telegram_payment_charge_id`. Activates/extends subscriptions in a `BEGIN IMMEDIATE` transaction, generates 15-minute `creates_join_request=True` invite link(s), awards referrer bonus on first purchase, and alerts all owners. |
| **Join request** | Inspects the signed link name (`sa:<chat>:<user>:<nonce>`). Approves matching paid users, declines expired/unpaid users with a localized screen, and ignores unrelated channel links. |
| **Background sweep (5 min)** | Sends 24h reminders once, removes expired non-owner/non-admin members, delivers due abandoned-checkout & win-back nudges, and runs scheduled SQLite backups. |

## Architecture

```mermaid
flowchart LR
    subgraph Telegram
        U["Users · 8 langs"]
        O["Owners · /admin"]
        CH["Private Channels"]
    end

    subgraph Core
        R["aiogram 3 Routers<br/>user · payments · admin · access"]
        DB[("SQLite WAL<br/>BEGIN IMMEDIATE")]
        AUTO["Background Sweeper<br/>expiry · reminders · win-back · backup"]
    end

    subgraph External
        AI["DeepSeek AI<br/>DeepL · Google fallback"]
        STARS["Telegram Stars XTR"]
    end

    U <--> R
    O <--> R
    R <--> DB
    R <--> STARS
    R --> CH
    O -->|1-click translate| AI
    AUTO <--> DB
    AUTO -->|nudges & reminders| U
    AUTO -->|.sqlite3.gz backup| O
    AUTO -->|expire / kick| CH
```

## Quick start

### 1. Prerequisites

- Python 3.12+ for local/systemd deployment, or Docker + Docker Compose on a VPS.
- A Telegram bot token from [@BotFather](https://t.me/BotFather).
- Private Telegram channel(s) where the bot is an administrator with
  **Invite users via link** and **Ban users** permissions.
- Numeric Telegram ID(s) of the bot owner(s) (e.g. via `@userinfobot`).

### 2. Configure

```bash
cp .env.example .env
$EDITOR .env
```

Fill `BOT_TOKEN` and `OWNER_IDS` (plus optional `DEEPSEEK_API_KEY` for AI
translation).

### 3. Run with Docker Compose

```bash
docker compose up -d --build
docker compose logs -f bot
```

SQLite state and rolling `.sqlite3.gz` backups persist in the `bot_data` named
volume mounted at `/app/data`.

### 4. Or run locally with Python venv

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

## Commands and deep links

| Command / Link | Who | Purpose |
|---|---|---|
| `/start` | Users | Open localized home menu |
| `/catalog` | Users | Jump straight to channels & VIP bundles |
| `/subs` | Users | View active subscriptions, get fresh invite links, or renew |
| `/lang` | Users | Switch interface language (8 languages) |
| `/help` | Users | Show localized FAQ screen |
| `/cancel` | Everyone | Cancel active input state (owners return to `/admin`) |
| `/admin` | Owners | Open the owner control panel (private chat only) |
| `?start=ref_<id>` | Users | Referral signup (validated against existing users) |
| `?start=promo_<CODE>` | Users | Auto-apply discount or activate trial promo on start |
| `?start=ch_<chat_id>` | Users | Deep-link directly to a channel card |
| `?start=bd_<bundle_id>` | Users | Deep-link directly to a VIP bundle card |
| `?start=<utm_tag>` | Users | Track acquisition source in analytics & CSV exports |

## Configuration

| Variable | Required | Default | Purpose |
|---|:---:|---|---|
| `BOT_TOKEN` | Yes | — | Bot token from `@BotFather` |
| `OWNER_IDS` | Yes | — | Comma/space-separated owner Telegram IDs (`OWNER_ID` also accepted and merged) |
| `DATABASE_PATH` | No | `data/bot.sqlite3` | SQLite database path (WAL mode enabled automatically) |
| `DEEPSEEK_API_KEY` | No | — | DeepSeek API key for 1-call batch JSON translation (`deepseek-chat`) |
| `DEEPSEEK_MODEL` | No | `deepseek-chat` | Override DeepSeek model name |
| `DEEPSEEK_BASE_URL` | No | `https://api.deepseek.com` | Override OpenAI-compatible base URL |
| `DEEPL_API_KEY` | No | — | Optional DeepL fallback (`:fx` keys route to `api-free.deepl.com`) |
| `LOG_LEVEL` | No | `INFO` | Standard Python logging level |

## Reliability and safety

- **True SQLite transactions:** `isolation_level=None` paired with explicit
  `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` (`Store._tx()`) in WAL mode with
  `busy_timeout=5000` and `foreign_keys=ON`.
- **Anti-race & idempotency:** Free 100%-discount checkouts and trial promos
  consume usage atomically via `try_redeem_promo()` before access is granted;
  Stars deliveries are idempotent on `telegram_payment_charge_id`.
- **Safe refunds:** Refund buttons reference SQLite `rowid` instead of shifting
  list indices, verify ownership and unrefunded state, and audit-notify all
  owners.
- **Strict owner isolation:** Every admin message handler, FSM state, and
  callback is guarded by `_OwnerPrivateFilter` / `_is_owner_callback` requiring
  private chat + `OWNER_IDS` membership; owners are never removed by expiry
  sweeps.
- **CSV & HTML safety:** Exported CSV cells neutralize spreadsheet formula
  prefixes (`=`, `+`, `-`, `@`); callback alerts strip HTML/`<tg-emoji>` tags
  and cap length at 200 chars; AI translations undergo strict tag & placeholder
  validation before saving.
- **WAL-safe backups:** Uses SQLite's online `connection.backup()` API instead
  of raw file copies, preventing torn reads during active writes.

## Tests

```bash
pip install -r requirements-dev.txt
ruff check .
pytest -q
```

**98 tests** pass cleanly across 6 test modules (run automatically on every push
via [GitHub Actions CI](.github/workflows/ci.yml)):

| Suite | Coverage |
|---|---|
| `tests/test_e2e_user_payments.py` | 42 full-Dispatcher E2E tests: all 8 languages, English default, deep links, media transitions, promos & concurrent double-tap races, Stars checkout, referrals, join requests, sweeps, Bot API fallbacks |
| `tests/test_e2e_admin_security.py` | 15 full-Dispatcher E2E tests: multi-owner access, non-owner & group isolation, 8-lang channels/bundles/screens/buttons, promo wizard, `rowid` refunds, segmented broadcasts, stats, CSV, callback fuzzing |
| `tests/test_automation.py` | Abandoned-checkout & win-back nudges, promo issuance, blocked-user handling, conversion tracking, `.sqlite3.gz` decompression/integrity, local retention, admin menus |
| `tests/test_features.py` | Non-destructive legacy migrations, atomic rollback, DeepSeek batch validation & per-language fallback, RTL/HTML balance, CSV formula neutralization, multi-owner parsing |
| `tests/test_admin.py` & `tests/test_access.py` | Channel inspection, invite links, join-request filtering, tariff validation, owner checks |

## Project layout

```text
main.py                        # Entrypoint, polling, sweeper & automation loop
bot/
  access.py                    # Join-request links, approval, reminders & expiry kick
  admin.py                     # Owner panel: channels & VIP bundles + 8-lang localization
  admin_custom.py              # 18 screens, media, URL links, 17 buttons & emoji customizer
  admin_ops.py                 # Stats, CSV, subscribers, refunds, promos, broadcasts, nudges, backups
  analytics.py                 # Revenue, funnel, language, UTM & promo analytics + CSV exporters
  automation.py                # Abandoned-checkout & win-back nudges + WAL-safe owner backups
  i18n.py                      # 8-language screens, buttons, strings & locale detection (EN default)
  icons.py                     # Curated TgAndroidIcons custom emoji catalog
  owners.py                    # Multi-owner ID parser & normalizer
  payments.py                  # Telegram Stars (XTR) checkout, pre-checkout & referral rewards
  rich.py                      # HTML/media/button helpers with Bot API 9.4 fallback
  store.py                     # Thread-safe SQLite WAL store, migrations & online backup API
  translator.py                # DeepSeek AI batch JSON translator + DeepL / Google fallback
  ui.py                        # Dynamic inline screen builders & live admin previews
  user.py                      # Customer navigation, deep links, promos & language switcher
docs/preview/overview.png      # Showcase card
compose.yaml · Dockerfile      # Non-root container setup
pyproject.toml                 # Project metadata, pytest & ruff config
```

## License

[MIT](LICENSE)
