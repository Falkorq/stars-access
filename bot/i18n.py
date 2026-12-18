"""Multi-language support (EN/RU/ES/DE/FR/PT/ID/AR), TgAndroidIcons-styled default screens, and UI strings."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from . import icons as ic

LANGUAGES: tuple[str, ...] = ("en", "ru", "es", "de", "fr", "pt", "id", "ar")
DEFAULT_LANG = "en"

LANGUAGE_NAMES: dict[str, str] = {
    "en": "🇬🇧 English",
    "ru": "🇷🇺 Русский",
    "es": "🇪🇸 Español",
    "de": "🇩🇪 Deutsch",
    "fr": "🇫🇷 Français",
    "pt": "🇵🇹 Português",
    "id": "🇮🇩 Bahasa Indonesia",
    "ar": "🇸🇦 العربية",
}

LANGUAGE_SHORT: dict[str, str] = {
    "en": "EN",
    "ru": "RU",
    "es": "ES",
    "de": "DE",
    "fr": "FR",
    "pt": "PT",
    "id": "ID",
    "ar": "AR",
}

SCREEN_KEYS: tuple[str, ...] = (
    "home",
    "catalog",
    "catalog_empty",
    "channel_card",
    "bundle_card",
    "subscriptions",
    "subscriptions_empty",
    "help",
    "referral",
    "promo",
    "language",
    "payment_success",
    "access_link",
    "reminder",
    "join_declined",
    "expired_notice",
    "nudge_checkout",
    "nudge_winback",
)

SCREEN_LABELS_ADMIN: dict[str, str] = {
    "home": "Главный (/start)",
    "catalog": "Каталог",
    "catalog_empty": "Каталог пуст",
    "channel_card": "Карточка канала",
    "bundle_card": "Карточка VIP",
    "subscriptions": "Мои подписки",
    "subscriptions_empty": "Нет подписок",
    "help": "Помощь / FAQ",
    "referral": "Рефералы",
    "promo": "Промокод",
    "language": "Выбор языка",
    "payment_success": "После оплаты",
    "access_link": "Выдача ссылки",
    "reminder": "Напоминание",
    "join_declined": "Отказ заявки",
    "expired_notice": "Истечение",
    "nudge_checkout": "Дожим оплаты",
    "nudge_winback": "Возврат (win-back)",
}

SCREEN_ICONS_ADMIN: dict[str, ic.Icon] = {
    "home": ic.WAVE,
    "catalog": ic.SHOP,
    "catalog_empty": ic.FOLDER,
    "channel_card": ic.CHANNEL,
    "bundle_card": ic.VIP,
    "subscriptions": ic.KEY,
    "subscriptions_empty": ic.LOCK,
    "help": ic.HELP,
    "referral": ic.USER_PLUS,
    "promo": ic.TAG,
    "language": ic.GLOBE,
    "payment_success": ic.VERIFIED,
    "access_link": ic.LINK_SPARKLE,
    "reminder": ic.REMINDER,
    "join_declined": ic.BAN,
    "expired_notice": ic.CLOCK,
    "nudge_checkout": ic.TREND_CIRCLE,
    "nudge_winback": ic.GIFT_SOLID,
}

SCREEN_PLACEHOLDERS: dict[str, str] = {
    "home": "{first_name}, {greeting_name}",
    "catalog": "{count}",
    "catalog_empty": "",
    "channel_card": "{title}, {description}, {status_block}, {promo_info}",
    "bundle_card": "{title}, {description}, {channels}, {promo_info}",
    "subscriptions": "{list}",
    "subscriptions_empty": "",
    "help": "",
    "referral": "{link}, {invited}, {buyers}, {earned_days}, {reward_text}",
    "promo": "{active_promo}",
    "language": "{current_lang}",
    "payment_success": "{title}, {expires_at}, {links}, {days}, {stars}",
    "access_link": "{title}, {link}",
    "reminder": "{title}, {days_left}, {expires_at}",
    "join_declined": "{title}",
    "expired_notice": "{title}",
    "nudge_checkout": "{title}, {days}, {stars}, {promo_note}",
    "nudge_winback": "{title}, {promo_note}",
}

BUTTON_KEYS: tuple[str, ...] = (
    "nav_catalog",
    "nav_subscriptions",
    "nav_promo",
    "nav_referral",
    "nav_help",
    "nav_language",
    "back_home",
    "back_catalog",
    "buy_tariff",
    "buy_tariff_discount",
    "get_link",
    "renew",
    "copy_ref",
    "share_ref",
    "apply_promo",
    "remove_promo",
    "join_channel",
)

BUTTON_LABELS_ADMIN: dict[str, str] = {
    "nav_catalog": "Каталог",
    "nav_subscriptions": "Мои подписки",
    "nav_promo": "Промокод",
    "nav_referral": "Рефералы",
    "nav_help": "Помощь",
    "nav_language": "Язык",
    "back_home": "Главное меню",
    "back_catalog": "К каталогу",
    "buy_tariff": "Тариф ({days}, {stars})",
    "buy_tariff_discount": "Тариф со скидкой",
    "get_link": "Ссылка ({title})",
    "renew": "Продлить",
    "copy_ref": "Скопировать реф.",
    "share_ref": "Поделиться реф.",
    "apply_promo": "Ввести промокод",
    "remove_promo": "Убрать промокод",
    "join_channel": "Войти в канал",
}

DEFAULT_BUTTON_STYLES: dict[str, str | None] = {
    "nav_catalog": "primary",
    "buy_tariff": "success",
    "buy_tariff_discount": "success",
    "renew": "success",
    "join_channel": "success",
    "copy_ref": "primary",
    "remove_promo": "danger",
}

DEFAULT_SCREENS: dict[str, dict[str, str]] = {
    "ru": {
        "home": (
            f"{ic.WAVE} <b>Добро пожаловать{{greeting_name}}!</b>\n\n"
            "<blockquote>Доступ к закрытым каналам и VIP-пакетам с мгновенной оплатой через Telegram Stars.</blockquote>\n\n"
            "Выберите раздел ниже:"
        ),
        "catalog": (
            f"{ic.SHOP} <b>Каталог доступов</b>\n\n"
            "Выберите канал или VIP-пакет, чтобы посмотреть описание и тарифы:"
        ),
        "catalog_empty": (
            f"{ic.FOLDER} <b>Каталог пока пуст</b>\n\n"
            "Сейчас нет доступных позиций в продаже. Загляните чуть позже!"
        ),
        "channel_card": (
            f"{ic.CHANNEL} <b>{{title}}</b>\n\n"
            "{description}{status_block}{promo_info}\n"
            f"{ic.CARD} <b>Выберите срок подписки:</b>"
        ),
        "bundle_card": (
            f"{ic.VIP} <b>{{title}}</b>\n\n"
            "{description}\n\n"
            "<blockquote><b>Включённые каналы:</b>\n{channels}</blockquote>"
            "{promo_info}\n"
            f"{ic.CARD} <b>Выберите срок подписки:</b>"
        ),
        "subscriptions": (
            f"{ic.KEY} <b>Ваши активные подписки</b>\n\n"
            "<blockquote>{list}</blockquote>\n\n"
            "<i>Нажмите на канал, чтобы получить свежую персональную ссылку, или продлите доступ заранее.</i>"
        ),
        "subscriptions_empty": (
            f"{ic.LOCK} <b>Активных подписок пока нет</b>\n\n"
            "Откройте каталог, чтобы выбрать канал или VIP-пакет."
        ),
        "help": (
            f"{ic.HELP} <b>Как это работает</b>\n\n"
            "<blockquote>"
            "1. Откройте каталог и выберите канал или VIP-пакет.\n"
            "2. Выберите срок и оплатите подписку через Telegram Stars.\n"
            "3. Бот мгновенно выдаст персональную ссылку на вступление.\n"
            "4. За 24 часа до конца срока придёт напоминание о продлении."
            "</blockquote>\n\n"
            "<i>По истечении срока доступ закрывается автоматически — его можно продлить в любой момент.</i>"
        ),
        "referral": (
            f"{ic.USER_PLUS} <b>Реферальная программа</b>\n\n"
            "<blockquote>{reward_text}</blockquote>\n\n"
            f"{ic.LINK} <b>Ваша ссылка:</b>\n<code>{{link}}</code>\n\n"
            f"{ic.BAR_CHART} <b>Ваша статистика:</b>\n"
            "• Приглашено: <b>{invited}</b>\n"
            "• Оплатили: <b>{buyers}</b>\n"
            "• Бонусных дней: <b>{earned_days}</b>"
        ),
        "promo": (
            f"{ic.TAG} <b>Промокод</b>\n\n"
            "{active_promo}"
            "Отправьте промокод сообщением ниже — он активирует скидку или бесплатный пробный период."
        ),
        "language": (
            f"{ic.GLOBE} <b>Язык интерфейса</b>\n\n"
            "Текущий язык: <b>{current_lang}</b>\n"
            "Выберите удобный язык ниже:"
        ),
        "payment_success": (
            f"{ic.VERIFIED} <b>Оплата прошла успешно!</b>\n\n"
            "<blockquote>"
            f"{ic.LAYERS} Доступ: <b>{{title}}</b>\n"
            f"{ic.CALENDAR} Активно до: <b>{{expires_at}}</b>"
            "</blockquote>\n\n"
            f"{ic.LINK_SPARKLE} <b>Ссылка для вступления:</b>\n{{links}}"
        ),
        "access_link": (
            f"{ic.LINK_SPARKLE} <b>Персональный доступ — {{title}}</b>\n\n"
            "Нажмите кнопку ниже, чтобы подать заявку — бот одобрит её автоматически.\n"
            "<code>{link}</code>\n\n"
            f"<i>{ic.CLOCK} Ссылка действует 15 минут и работает только для вашего аккаунта.</i>"
        ),
        "reminder": (
            f"{ic.REMINDER} <b>Скоро окончание подписки</b>\n\n"
            "<blockquote>Доступ к <b>{title}</b> заканчивается примерно через <b>{days_left} дн.</b> ({expires_at}).</blockquote>\n\n"
            "Продлите подписку заранее — оставшееся время сохранится."
        ),
        "join_declined": (
            f"{ic.BAN} <b>Доступ не активен</b>\n\n"
            "Ваша подписка на <b>{title}</b> закончилась или ещё не оплачена. Оформите доступ в каталоге."
        ),
        "expired_notice": (
            f"{ic.CLOCK} <b>Срок подписки истёк</b>\n\n"
            "Доступ к <b>{title}</b> закрыт. Вы можете продлить подписку в любое время по кнопке ниже."
        ),
        "nudge_checkout": (
            f"{ic.REMINDER} <b>Незавершённая оплата</b>\n\n"
            "<blockquote>Вы остановились в шаге от доступа к <b>{title}</b> ({days} дн. · {stars} ⭐).</blockquote>"
            "{promo_note}\n\n"
            "Нажмите кнопку ниже, чтобы завершить оформление в 1 клик."
        ),
        "nudge_winback": (
            f"{ic.GIFT_SOLID} <b>Возвращайтесь в {{title}}!</b>\n\n"
            "<blockquote>Ваша подписка недавно закончилась, а внутри уже ждут новые публикации.</blockquote>"
            "{promo_note}\n\n"
            "Продлите доступ в любое удобное время по кнопке ниже."
        ),
    },
    "en": {
        "home": (
            f"{ic.WAVE} <b>Welcome{{greeting_name}}!</b>\n\n"
            "<blockquote>Instant access to private channels and VIP bundles with Telegram Stars.</blockquote>\n\n"
            "Choose a section below:"
        ),
        "catalog": (
            f"{ic.SHOP} <b>Access Catalog</b>\n\n"
            "Pick a channel or VIP bundle to explore details and plans:"
        ),
        "catalog_empty": (
            f"{ic.FOLDER} <b>Catalog is empty</b>\n\n"
            "No channels are available right now. Please check back soon!"
        ),
        "channel_card": (
            f"{ic.CHANNEL} <b>{{title}}</b>\n\n"
            "{description}{status_block}{promo_info}\n"
            f"{ic.CARD} <b>Choose a plan:</b>"
        ),
        "bundle_card": (
            f"{ic.VIP} <b>{{title}}</b>\n\n"
            "{description}\n\n"
            "<blockquote><b>Included channels:</b>\n{channels}</blockquote>"
            "{promo_info}\n"
            f"{ic.CARD} <b>Choose a plan:</b>"
        ),
        "subscriptions": (
            f"{ic.KEY} <b>Your Active Subscriptions</b>\n\n"
            "<blockquote>{list}</blockquote>\n\n"
            "<i>Tap a channel to generate a fresh personal invite link, or renew early.</i>"
        ),
        "subscriptions_empty": (
            f"{ic.LOCK} <b>No active subscriptions yet</b>\n\n"
            "Open the catalog to browse available channels and VIP bundles."
        ),
        "help": (
            f"{ic.HELP} <b>How It Works</b>\n\n"
            "<blockquote>"
            "1. Open the catalog and choose a channel or VIP bundle.\n"
            "2. Pick a duration and pay with Telegram Stars.\n"
            "3. Receive your personal invite link instantly.\n"
            "4. Get a reminder 24 hours before expiry."
            "</blockquote>\n\n"
            "<i>When your plan ends, access is revoked automatically and can be renewed anytime.</i>"
        ),
        "referral": (
            f"{ic.USER_PLUS} <b>Referral Program</b>\n\n"
            "<blockquote>{reward_text}</blockquote>\n\n"
            f"{ic.LINK} <b>Your link:</b>\n<code>{{link}}</code>\n\n"
            f"{ic.BAR_CHART} <b>Your stats:</b>\n"
            "• Invited: <b>{invited}</b>\n"
            "• Buyers: <b>{buyers}</b>\n"
            "• Bonus days earned: <b>{earned_days}</b>"
        ),
        "promo": (
            f"{ic.TAG} <b>Promo Code</b>\n\n"
            "{active_promo}"
            "Send your promo code in a message below to unlock a discount or free trial."
        ),
        "language": (
            f"{ic.GLOBE} <b>Interface Language</b>\n\n"
            "Current language: <b>{current_lang}</b>\n"
            "Choose your preferred language below:"
        ),
        "payment_success": (
            f"{ic.VERIFIED} <b>Payment successful!</b>\n\n"
            "<blockquote>"
            f"{ic.LAYERS} Access: <b>{{title}}</b>\n"
            f"{ic.CALENDAR} Active until: <b>{{expires_at}}</b>"
            "</blockquote>\n\n"
            f"{ic.LINK_SPARKLE} <b>Invite link(s):</b>\n{{links}}"
        ),
        "access_link": (
            f"{ic.LINK_SPARKLE} <b>Personal Invite — {{title}}</b>\n\n"
            "Tap the button below to join — your request will be approved automatically.\n"
            "<code>{link}</code>\n\n"
            f"<i>{ic.CLOCK} Valid for 15 minutes and bound to your account only.</i>"
        ),
        "reminder": (
            f"{ic.REMINDER} <b>Subscription Expiring Soon</b>\n\n"
            "<blockquote>Your access to <b>{title}</b> expires in about <b>{days_left} day(s)</b> ({expires_at}).</blockquote>\n\n"
            "Renew early — remaining days are added automatically."
        ),
        "join_declined": (
            f"{ic.BAN} <b>Access Inactive</b>\n\n"
            "Your subscription to <b>{title}</b> is inactive or expired. Please renew in the catalog."
        ),
        "expired_notice": (
            f"{ic.CLOCK} <b>Subscription Expired</b>\n\n"
            "Access to <b>{title}</b> has been closed. You can renew anytime below."
        ),
        "nudge_checkout": (
            f"{ic.REMINDER} <b>Finish Your Checkout</b>\n\n"
            "<blockquote>You were one tap away from instant access to <b>{title}</b> ({days}d · {stars} ⭐).</blockquote>"
            "{promo_note}\n\n"
            "Tap below to complete your subscription anytime."
        ),
        "nudge_winback": (
            f"{ic.GIFT_SOLID} <b>We Miss You in {{title}}!</b>\n\n"
            "<blockquote>Your subscription ended recently — come back and unlock all the latest content.</blockquote>"
            "{promo_note}\n\n"
            "Tap below to rejoin in seconds."
        ),
    },
    "es": {
        "home": (
            f"{ic.WAVE} <b>¡Bienvenido{{greeting_name}}!</b>\n\n"
            "<blockquote>Acceso instantáneo a canales privados y paquetes VIP con Telegram Stars.</blockquote>\n\n"
            "Elige una sección abajo:"
        ),
        "catalog": (
            f"{ic.SHOP} <b>Catálogo de accesos</b>\n\n"
            "Selecciona un canal o paquete VIP para ver los detalles y tarifas:"
        ),
        "catalog_empty": (
            f"{ic.FOLDER} <b>Catálogo vacío</b>\n\n"
            "No hay canales disponibles en este momento. ¡Vuelve pronto!"
        ),
        "channel_card": (
            f"{ic.CHANNEL} <b>{{title}}</b>\n\n"
            "{description}{status_block}{promo_info}\n"
            f"{ic.CARD} <b>Elige un plan:</b>"
        ),
        "bundle_card": (
            f"{ic.VIP} <b>{{title}}</b>\n\n"
            "{description}\n\n"
            "<blockquote><b>Canales incluidos:</b>\n{channels}</blockquote>"
            "{promo_info}\n"
            f"{ic.CARD} <b>Elige un plan:</b>"
        ),
        "subscriptions": (
            f"{ic.KEY} <b>Tus suscripciones activas</b>\n\n"
            "<blockquote>{list}</blockquote>\n\n"
            "<i>Pulsa un canal para generar un enlace nuevo o renueva tu acceso.</i>"
        ),
        "subscriptions_empty": (
            f"{ic.LOCK} <b>Sin suscripciones activas</b>\n\n"
            "Abre el catálogo para explorar canales y paquetes VIP."
        ),
        "help": (
            f"{ic.HELP} <b>Cómo funciona</b>\n\n"
            "<blockquote>"
            "1. Abre el catálogo y elige un canal o paquete VIP.\n"
            "2. Selecciona la duración y paga con Telegram Stars.\n"
            "3. Recibirás tu enlace personal al instante.\n"
            "4. Te avisaremos 24 horas antes del vencimiento."
            "</blockquote>\n\n"
            "<i>Al vencer, el acceso se revoca automáticamente y puedes renovar cuando quieras.</i>"
        ),
        "referral": (
            f"{ic.USER_PLUS} <b>Programa de referidos</b>\n\n"
            "<blockquote>{reward_text}</blockquote>\n\n"
            f"{ic.LINK} <b>Tu enlace:</b>\n<code>{{link}}</code>\n\n"
            f"{ic.BAR_CHART} <b>Tus estadísticas:</b>\n"
            "• Invitados: <b>{invited}</b>\n"
            "• Compradores: <b>{buyers}</b>\n"
            "• Días extra ganados: <b>{earned_days}</b>"
        ),
        "promo": (
            f"{ic.TAG} <b>Código promocional</b>\n\n"
            "{active_promo}"
            "Envía tu código promocional abajo para activar un descuento o prueba gratis."
        ),
        "language": (
            f"{ic.GLOBE} <b>Idioma de la interfaz</b>\n\n"
            "Idioma actual: <b>{current_lang}</b>\n"
            "Elige tu idioma preferido:"
        ),
        "payment_success": (
            f"{ic.VERIFIED} <b>¡Pago realizado con éxito!</b>\n\n"
            "<blockquote>"
            f"{ic.LAYERS} Acceso: <b>{{title}}</b>\n"
            f"{ic.CALENDAR} Activo hasta: <b>{{expires_at}}</b>"
            "</blockquote>\n\n"
            f"{ic.LINK_SPARKLE} <b>Enlace(s) de acceso:</b>\n{{links}}"
        ),
        "access_link": (
            f"{ic.LINK_SPARKLE} <b>Acceso personal — {{title}}</b>\n\n"
            "Pulsa el botón abajo para entrar — tu solicitud se aprobará al instante.\n"
            "<code>{link}</code>\n\n"
            f"<i>{ic.CLOCK} Válido durante 15 minutos y exclusivo para tu cuenta.</i>"
        ),
        "reminder": (
            f"{ic.REMINDER} <b>Tu suscripción vence pronto</b>\n\n"
            "<blockquote>Tu acceso a <b>{title}</b> vence en aprox. <b>{days_left} día(s)</b> ({expires_at}).</blockquote>\n\n"
            "Renueva con tiempo: los días restantes se acumulan."
        ),
        "join_declined": (
            f"{ic.BAN} <b>Acceso inactivo</b>\n\n"
            "Tu suscripción a <b>{title}</b> está inactiva o vencida. Renuévala en el catálogo."
        ),
        "expired_notice": (
            f"{ic.CLOCK} <b>Suscripción vencida</b>\n\n"
            "El acceso a <b>{title}</b> se ha cerrado. Puedes renovar cuando quieras abajo."
        ),
        "nudge_checkout": (
            f"{ic.REMINDER} <b>Completa tu suscripción</b>\n\n"
            "<blockquote>Te quedaste a un paso del acceso instantáneo a <b>{title}</b> ({days} d · {stars} ⭐).</blockquote>"
            "{promo_note}\n\n"
            "Toca abajo para finalizar tu pago en un instante."
        ),
        "nudge_winback": (
            f"{ic.GIFT_SOLID} <b>¡Te extrañamos en {{title}}!</b>\n\n"
            "<blockquote>Tu suscripción venció hace poco y ya hay nuevo contenido esperándote.</blockquote>"
            "{promo_note}\n\n"
            "Vuelve a entrar cuando quieras desde el botón de abajo."
        ),
    },
    "de": {
        "home": (
            f"{ic.WAVE} <b>Willkommen{{greeting_name}}!</b>\n\n"
            "<blockquote>Sofortiger Zugang zu privaten Kanälen und VIP-Paketen mit Telegram Stars.</blockquote>\n\n"
            "Wähle unten einen Bereich:"
        ),
        "catalog": (
            f"{ic.SHOP} <b>Zugangskatalog</b>\n\n"
            "Wähle einen Kanal oder ein VIP-Paket, um Details und Tarife zu sehen:"
        ),
        "catalog_empty": (
            f"{ic.FOLDER} <b>Katalog ist leer</b>\n\n"
            "Derzeit sind keine Kanäle verfügbar. Schau bald wieder vorbei!"
        ),
        "channel_card": (
            f"{ic.CHANNEL} <b>{{title}}</b>\n\n"
            "{description}{status_block}{promo_info}\n"
            f"{ic.CARD} <b>Wähle eine Laufzeit:</b>"
        ),
        "bundle_card": (
            f"{ic.VIP} <b>{{title}}</b>\n\n"
            "{description}\n\n"
            "<blockquote><b>Enthaltene Kanäle:</b>\n{channels}</blockquote>"
            "{promo_info}\n"
            f"{ic.CARD} <b>Wähle eine Laufzeit:</b>"
        ),
        "subscriptions": (
            f"{ic.KEY} <b>Deine aktiven Abos</b>\n\n"
            "<blockquote>{list}</blockquote>\n\n"
            "<i>Tippe auf einen Kanal für einen neuen Link oder verlängere rechtzeitig.</i>"
        ),
        "subscriptions_empty": (
            f"{ic.LOCK} <b>Noch keine aktiven Abos</b>\n\n"
            "Öffne den Katalog, um Kanäle und VIP-Pakete zu entdecken."
        ),
        "help": (
            f"{ic.HELP} <b>So funktioniert es</b>\n\n"
            "<blockquote>"
            "1. Öffne den Katalog und wähle einen Kanal oder ein VIP-Paket.\n"
            "2. Wähle die Laufzeit und bezahle mit Telegram Stars.\n"
            "3. Du erhältst sofort deinen persönlichen Einladungslink.\n"
            "4. 24 Stunden vor Ablauf erhältst du eine Erinnerung."
            "</blockquote>\n\n"
            "<i>Nach Ablauf endet der Zugang automatisch und kann jederzeit verlängert werden.</i>"
        ),
        "referral": (
            f"{ic.USER_PLUS} <b>Empfehlungsprogramm</b>\n\n"
            "<blockquote>{reward_text}</blockquote>\n\n"
            f"{ic.LINK} <b>Dein Link:</b>\n<code>{{link}}</code>\n\n"
            f"{ic.BAR_CHART} <b>Deine Statistik:</b>\n"
            "• Eingeladen: <b>{invited}</b>\n"
            "• Käufer: <b>{buyers}</b>\n"
            "• Bonustage: <b>{earned_days}</b>"
        ),
        "promo": (
            f"{ic.TAG} <b>Promocode</b>\n\n"
            "{active_promo}"
            "Sende deinen Promocode als Nachricht, um einen Rabatt oder Testzugang zu aktivieren."
        ),
        "language": (
            f"{ic.GLOBE} <b>Sprache der Oberfläche</b>\n\n"
            "Aktuelle Sprache: <b>{current_lang}</b>\n"
            "Wähle deine bevorzugte Sprache:"
        ),
        "payment_success": (
            f"{ic.VERIFIED} <b>Zahlung erfolgreich!</b>\n\n"
            "<blockquote>"
            f"{ic.LAYERS} Zugang: <b>{{title}}</b>\n"
            f"{ic.CALENDAR} Aktiv bis: <b>{{expires_at}}</b>"
            "</blockquote>\n\n"
            f"{ic.LINK_SPARKLE} <b>Einladungslink(s):</b>\n{{links}}"
        ),
        "access_link": (
            f"{ic.LINK_SPARKLE} <b>Persönlicher Zugang — {{title}}</b>\n\n"
            "Tippe auf den Button unten — deine Anfrage wird automatisch bestätigt.\n"
            "<code>{link}</code>\n\n"
            f"<i>{ic.CLOCK} 15 Minuten gültig und nur für dein Konto bestimmt.</i>"
        ),
        "reminder": (
            f"{ic.REMINDER} <b>Abo läuft bald ab</b>\n\n"
            "<blockquote>Dein Zugang zu <b>{title}</b> endet in ca. <b>{days_left} Tag(en)</b> ({expires_at}).</blockquote>\n\n"
            "Verlängere rechtzeitig — verbleibende Tage bleiben erhalten."
        ),
        "join_declined": (
            f"{ic.BAN} <b>Zugang inaktiv</b>\n\n"
            "Dein Abo für <b>{title}</b> ist inaktiv oder abgelaufen. Bitte verlängere im Katalog."
        ),
        "expired_notice": (
            f"{ic.CLOCK} <b>Abo abgelaufen</b>\n\n"
            "Der Zugang zu <b>{title}</b> wurde geschlossen. Du kannst jederzeit unten verlängern."
        ),
        "nudge_checkout": (
            f"{ic.REMINDER} <b>Zahlung noch offen</b>\n\n"
            "<blockquote>Du warst nur einen Klick vom sofortigen Zugang zu <b>{title}</b> ({days} T. · {stars} ⭐) entfernt.</blockquote>"
            "{promo_note}\n\n"
            "Tippe unten, um dein Abo abzuschließen."
        ),
        "nudge_winback": (
            f"{ic.GIFT_SOLID} <b>Willkommen zurück bei {{title}}!</b>\n\n"
            "<blockquote>Dein Abo ist kürzlich abgelaufen — neue Inhalte warten bereits auf dich.</blockquote>"
            "{promo_note}\n\n"
            "Verlängere deinen Zugang jederzeit mit einem Klick unten."
        ),
    },
    "fr": {
        "home": (
            f"{ic.WAVE} <b>Bienvenue{{greeting_name}} !</b>\n\n"
            "<blockquote>Accès instantané aux chaînes privées et packs VIP avec Telegram Stars.</blockquote>\n\n"
            "Choisissez une section ci-dessous :"
        ),
        "catalog": (
            f"{ic.SHOP} <b>Catalogue des accès</b>\n\n"
            "Sélectionnez une chaîne ou un pack VIP pour voir les détails et tarifs :"
        ),
        "catalog_empty": (
            f"{ic.FOLDER} <b>Catalogue vide</b>\n\n"
            "Aucune chaîne n'est disponible pour le moment. Revenez bientôt !"
        ),
        "channel_card": (
            f"{ic.CHANNEL} <b>{{title}}</b>\n\n"
            "{description}{status_block}{promo_info}\n"
            f"{ic.CARD} <b>Choisissez une durée :</b>"
        ),
        "bundle_card": (
            f"{ic.VIP} <b>{{title}}</b>\n\n"
            "{description}\n\n"
            "<blockquote><b>Chaînes incluses :</b>\n{channels}</blockquote>"
            "{promo_info}\n"
            f"{ic.CARD} <b>Choisissez une durée :</b>"
        ),
        "subscriptions": (
            f"{ic.KEY} <b>Vos abonnements actifs</b>\n\n"
            "<blockquote>{list}</blockquote>\n\n"
            "<i>Appuyez sur une chaîne pour obtenir un nouveau lien ou renouveler votre accès.</i>"
        ),
        "subscriptions_empty": (
            f"{ic.LOCK} <b>Aucun abonnement actif</b>\n\n"
            "Ouvrez le catalogue pour découvrir les chaînes et packs VIP."
        ),
        "help": (
            f"{ic.HELP} <b>Comment ça marche</b>\n\n"
            "<blockquote>"
            "1. Ouvrez le catalogue et choisissez une chaîne ou un pack VIP.\n"
            "2. Sélectionnez la durée et payez avec Telegram Stars.\n"
            "3. Recevez votre lien personnel instantanément.\n"
            "4. Un rappel arrive 24 heures avant l'expiration."
            "</blockquote>\n\n"
            "<i>À l'expiration, l'accès se ferme automatiquement et peut être renouvelé à tout moment.</i>"
        ),
        "referral": (
            f"{ic.USER_PLUS} <b>Programme de parrainage</b>\n\n"
            "<blockquote>{reward_text}</blockquote>\n\n"
            f"{ic.LINK} <b>Votre lien :</b>\n<code>{{link}}</code>\n\n"
            f"{ic.BAR_CHART} <b>Vos statistiques :</b>\n"
            "• Invités : <b>{invited}</b>\n"
            "• Acheteurs : <b>{buyers}</b>\n"
            "• Jours bonus : <b>{earned_days}</b>"
        ),
        "promo": (
            f"{ic.TAG} <b>Code promo</b>\n\n"
            "{active_promo}"
            "Envoyez votre code promo ci-dessous pour activer une réduction ou un essai gratuit."
        ),
        "language": (
            f"{ic.GLOBE} <b>Langue de l'interface</b>\n\n"
            "Langue actuelle : <b>{current_lang}</b>\n"
            "Choisissez votre langue préférée :"
        ),
        "payment_success": (
            f"{ic.VERIFIED} <b>Paiement réussi !</b>\n\n"
            "<blockquote>"
            f"{ic.LAYERS} Accès : <b>{{title}}</b>\n"
            f"{ic.CALENDAR} Actif jusqu'au : <b>{{expires_at}}</b>"
            "</blockquote>\n\n"
            f"{ic.LINK_SPARKLE} <b>Lien(s) d'invitation :</b>\n{{links}}"
        ),
        "access_link": (
            f"{ic.LINK_SPARKLE} <b>Accès personnel — {{title}}</b>\n\n"
            "Appuyez sur le bouton ci-dessous pour rejoindre — votre demande sera validée automatiquement.\n"
            "<code>{link}</code>\n\n"
            f"<i>{ic.CLOCK} Valable 15 minutes et réservé à votre compte uniquement.</i>"
        ),
        "reminder": (
            f"{ic.REMINDER} <b>Abonnement bientôt expiré</b>\n\n"
            "<blockquote>Votre accès à <b>{title}</b> expire dans environ <b>{days_left} jour(s)</b> ({expires_at}).</blockquote>\n\n"
            "Renouvelez à l'avance — les jours restants s'ajoutent."
        ),
        "join_declined": (
            f"{ic.BAN} <b>Accès inactif</b>\n\n"
            "Votre abonnement à <b>{title}</b> est inactif ou expiré. Renouvelez dans le catalogue."
        ),
        "expired_notice": (
            f"{ic.CLOCK} <b>Abonnement expiré</b>\n\n"
            "L'accès à <b>{title}</b> a été fermé. Vous pouvez renouveler à tout moment ci-dessous."
        ),
        "nudge_checkout": (
            f"{ic.REMINDER} <b>Finalisez votre paiement</b>\n\n"
            "<blockquote>Vous étiez à un clic de l'accès instantané à <b>{title}</b> ({days} j · {stars} ⭐).</blockquote>"
            "{promo_note}\n\n"
            "Appuyez ci-dessous pour terminer votre abonnement."
        ),
        "nudge_winback": (
            f"{ic.GIFT_SOLID} <b>Revenez sur {{title}} !</b>\n\n"
            "<blockquote>Votre abonnement s'est terminé récemment — de nouveaux contenus vous attendent déjà.</blockquote>"
            "{promo_note}\n\n"
            "Renouvelez votre accès en un instant ci-dessous."
        ),
    },
    "pt": {
        "home": (
            f"{ic.WAVE} <b>Bem-vindo{{greeting_name}}!</b>\n\n"
            "<blockquote>Acesso instantâneo a canais privados e pacotes VIP com Telegram Stars.</blockquote>\n\n"
            "Escolha uma seção abaixo:"
        ),
        "catalog": (
            f"{ic.SHOP} <b>Catálogo de acessos</b>\n\n"
            "Selecione um canal ou pacote VIP para ver os detalhes e planos:"
        ),
        "catalog_empty": (
            f"{ic.FOLDER} <b>Catálogo vazio</b>\n\n"
            "Nenhum canal está disponível no momento. Volte em breve!"
        ),
        "channel_card": (
            f"{ic.CHANNEL} <b>{{title}}</b>\n\n"
            "{description}{status_block}{promo_info}\n"
            f"{ic.CARD} <b>Escolha a duração:</b>"
        ),
        "bundle_card": (
            f"{ic.VIP} <b>{{title}}</b>\n\n"
            "{description}\n\n"
            "<blockquote><b>Canais incluídos:</b>\n{channels}</blockquote>"
            "{promo_info}\n"
            f"{ic.CARD} <b>Escolha a duração:</b>"
        ),
        "subscriptions": (
            f"{ic.KEY} <b>Suas assinaturas ativas</b>\n\n"
            "<blockquote>{list}</blockquote>\n\n"
            "<i>Toque em um canal para gerar um novo link pessoal ou renove antecipadamente.</i>"
        ),
        "subscriptions_empty": (
            f"{ic.LOCK} <b>Sem assinaturas ativas</b>\n\n"
            "Abra o catálogo para explorar canais e pacotes VIP."
        ),
        "help": (
            f"{ic.HELP} <b>Como funciona</b>\n\n"
            "<blockquote>"
            "1. Abra o catálogo e escolha um canal ou pacote VIP.\n"
            "2. Escolha a duração e pague com Telegram Stars.\n"
            "3. Receba seu link pessoal instantaneamente.\n"
            "4. Enviamos um lembrete 24 horas antes de vencer."
            "</blockquote>\n\n"
            "<i>Ao vencer, o acesso é encerrado automaticamente e pode ser renovado a qualquer momento.</i>"
        ),
        "referral": (
            f"{ic.USER_PLUS} <b>Programa de indicação</b>\n\n"
            "<blockquote>{reward_text}</blockquote>\n\n"
            f"{ic.LINK} <b>Seu link:</b>\n<code>{{link}}</code>\n\n"
            f"{ic.BAR_CHART} <b>Suas estatísticas:</b>\n"
            "• Convidados: <b>{invited}</b>\n"
            "• Compradores: <b>{buyers}</b>\n"
            "• Dias bônus: <b>{earned_days}</b>"
        ),
        "promo": (
            f"{ic.TAG} <b>Código promocional</b>\n\n"
            "{active_promo}"
            "Envie seu cupom abaixo para ativar um desconto ou período grátis."
        ),
        "language": (
            f"{ic.GLOBE} <b>Idioma da interface</b>\n\n"
            "Idioma atual: <b>{current_lang}</b>\n"
            "Escolha seu idioma preferido:"
        ),
        "payment_success": (
            f"{ic.VERIFIED} <b>Pagamento concluído!</b>\n\n"
            "<blockquote>"
            f"{ic.LAYERS} Acesso: <b>{{title}}</b>\n"
            f"{ic.CALENDAR} Ativo até: <b>{{expires_at}}</b>"
            "</blockquote>\n\n"
            f"{ic.LINK_SPARKLE} <b>Link(s) de acesso:</b>\n{{links}}"
        ),
        "access_link": (
            f"{ic.LINK_SPARKLE} <b>Acesso pessoal — {{title}}</b>\n\n"
            "Toque no botão abaixo para entrar — seu pedido será aprovado automaticamente.\n"
            "<code>{link}</code>\n\n"
            f"<i>{ic.CLOCK} Válido por 15 minutos e exclusivo para a sua conta.</i>"
        ),
        "reminder": (
            f"{ic.REMINDER} <b>Assinatura vencendo em breve</b>\n\n"
            "<blockquote>Seu acesso a <b>{title}</b> expira em aprox. <b>{days_left} dia(s)</b> ({expires_at}).</blockquote>\n\n"
            "Renove antes — os dias restantes são somados."
        ),
        "join_declined": (
            f"{ic.BAN} <b>Acesso inativo</b>\n\n"
            "Sua assinatura de <b>{title}</b> está inativa ou expirada. Renove no catálogo."
        ),
        "expired_notice": (
            f"{ic.CLOCK} <b>Assinatura expirada</b>\n\n"
            "O acesso a <b>{title}</b> foi encerrado. Você pode renovar a qualquer momento abaixo."
        ),
        "nudge_checkout": (
            f"{ic.REMINDER} <b>Finalize seu pagamento</b>\n\n"
            "<blockquote>Você ficou a um toque do acesso instantâneo a <b>{title}</b> ({days} d · {stars} ⭐).</blockquote>"
            "{promo_note}\n\n"
            "Toque abaixo para concluir sua assinatura agora."
        ),
        "nudge_winback": (
            f"{ic.GIFT_SOLID} <b>Volte para {{title}}!</b>\n\n"
            "<blockquote>Sua assinatura terminou recentemente e novos conteúdos já estão esperando por você.</blockquote>"
            "{promo_note}\n\n"
            "Renove seu acesso em segundos pelo botão abaixo."
        ),
    },
    "id": {
        "home": (
            f"{ic.WAVE} <b>Selamat datang{{greeting_name}}!</b>\n\n"
            "<blockquote>Akses instan ke channel privat dan paket VIP dengan pembayaran Telegram Stars.</blockquote>\n\n"
            "Pilih menu di bawah ini:"
        ),
        "catalog": (
            f"{ic.SHOP} <b>Katalog Akses</b>\n\n"
            "Pilih channel atau paket VIP untuk melihat detail dan pilihan durasi:"
        ),
        "catalog_empty": (
            f"{ic.FOLDER} <b>Katalog masih kosong</b>\n\n"
            "Belum ada channel yang tersedia saat ini. Silakan cek kembali nanti!"
        ),
        "channel_card": (
            f"{ic.CHANNEL} <b>{{title}}</b>\n\n"
            "{description}{status_block}{promo_info}\n"
            f"{ic.CARD} <b>Pilih paket:</b>"
        ),
        "bundle_card": (
            f"{ic.VIP} <b>{{title}}</b>\n\n"
            "{description}\n\n"
            "<blockquote><b>Channel yang termasuk:</b>\n{channels}</blockquote>"
            "{promo_info}\n"
            f"{ic.CARD} <b>Pilih paket:</b>"
        ),
        "subscriptions": (
            f"{ic.KEY} <b>Langganan Aktif Anda</b>\n\n"
            "<blockquote>{list}</blockquote>\n\n"
            "<i>Ketuk channel untuk membuat tautan undangan pribadi baru, atau perpanjang lebih awal.</i>"
        ),
        "subscriptions_empty": (
            f"{ic.LOCK} <b>Belum ada langganan aktif</b>\n\n"
            "Buka katalog untuk melihat channel dan paket VIP yang tersedia."
        ),
        "help": (
            f"{ic.HELP} <b>Cara Kerja</b>\n\n"
            "<blockquote>"
            "1. Buka katalog dan pilih channel atau paket VIP.\n"
            "2. Pilih durasi dan bayar dengan Telegram Stars.\n"
            "3. Terima tautan undangan pribadi secara instan.\n"
            "4. Dapatkan pengingat 24 jam sebelum masa aktif berakhir."
            "</blockquote>\n\n"
            "<i>Saat masa langganan berakhir, akses ditutup otomatis dan bisa diperpanjang kapan saja.</i>"
        ),
        "referral": (
            f"{ic.USER_PLUS} <b>Program Referral</b>\n\n"
            "<blockquote>{reward_text}</blockquote>\n\n"
            f"{ic.LINK} <b>Tautan Anda:</b>\n<code>{{link}}</code>\n\n"
            f"{ic.BAR_CHART} <b>Statistik Anda:</b>\n"
            "• Diundang: <b>{invited}</b>\n"
            "• Pembeli: <b>{buyers}</b>\n"
            "• Hari bonus diperoleh: <b>{earned_days}</b>"
        ),
        "promo": (
            f"{ic.TAG} <b>Kode Promo</b>\n\n"
            "{active_promo}"
            "Kirim kode promo Anda dalam pesan di bawah ini untuk mendapatkan diskon atau uji coba gratis."
        ),
        "language": (
            f"{ic.GLOBE} <b>Bahasa Antarmuka</b>\n\n"
            "Bahasa saat ini: <b>{current_lang}</b>\n"
            "Pilih bahasa yang Anda inginkan di bawah ini:"
        ),
        "payment_success": (
            f"{ic.VERIFIED} <b>Pembayaran berhasil!</b>\n\n"
            "<blockquote>"
            f"{ic.LAYERS} Akses: <b>{{title}}</b>\n"
            f"{ic.CALENDAR} Aktif hingga: <b>{{expires_at}}</b>"
            "</blockquote>\n\n"
            f"{ic.LINK_SPARKLE} <b>Tautan undangan:</b>\n{{links}}"
        ),
        "access_link": (
            f"{ic.LINK_SPARKLE} <b>Undangan Pribadi — {{title}}</b>\n\n"
            "Ketuk tombol di bawah untuk bergabung — permintaan Anda akan disetujui otomatis.\n"
            "<code>{link}</code>\n\n"
            f"<i>{ic.CLOCK} Berlaku 15 menit dan hanya untuk akun Anda.</i>"
        ),
        "reminder": (
            f"{ic.REMINDER} <b>Langganan Segera Berakhir</b>\n\n"
            "<blockquote>Akses Anda ke <b>{title}</b> akan berakhir sekitar <b>{days_left} hari</b> lagi ({expires_at}).</blockquote>\n\n"
            "Perpanjang lebih awal — sisa hari akan ditambahkan otomatis."
        ),
        "join_declined": (
            f"{ic.BAN} <b>Akses Tidak Aktif</b>\n\n"
            "Langganan Anda untuk <b>{title}</b> tidak aktif atau telah berakhir. Silakan perpanjang di katalog."
        ),
        "expired_notice": (
            f"{ic.CLOCK} <b>Langganan Berakhir</b>\n\n"
            "Akses ke <b>{title}</b> telah ditutup. Anda dapat memperpanjangnya kapan saja di bawah ini."
        ),
        "nudge_checkout": (
            f"{ic.REMINDER} <b>Selesaikan Pembayaran Anda</b>\n\n"
            "<blockquote>Anda tinggal selangkah lagi untuk akses instan ke <b>{title}</b> ({days} hari · {stars} ⭐).</blockquote>"
            "{promo_note}\n\n"
            "Ketuk tombol di bawah ini untuk menyelesaikan langganan Anda."
        ),
        "nudge_winback": (
            f"{ic.GIFT_SOLID} <b>Kembali ke {{title}}!</b>\n\n"
            "<blockquote>Langganan Anda baru saja berakhir — konten terbaru sudah menunggu di dalam.</blockquote>"
            "{promo_note}\n\n"
            "Perpanjang akses Anda kapan saja lewat tombol di bawah ini."
        ),
    },
    "ar": {
        "home": (
            f"{ic.WAVE} <b>مرحباً{{greeting_name}}!</b>\n\n"
            "<blockquote>وصول فوري إلى القنوات الخاصة وباقات VIP عبر الدفع بنجوم تيليجرام (Telegram Stars).</blockquote>\n\n"
            "اختر قسماً من القائمة أدناه:"
        ),
        "catalog": (
            f"{ic.SHOP} <b>كتالوج الاشتراكات</b>\n\n"
            "اختر قناة أو باقة VIP لعرض التفاصيل والخطط المتاحة:"
        ),
        "catalog_empty": (
            f"{ic.FOLDER} <b>الكتالوج فارغ حالياً</b>\n\n"
            "لا توجد قنوات متاحة في الوقت الحالي. يرجى التحقق لاحقاً!"
        ),
        "channel_card": (
            f"{ic.CHANNEL} <b>{{title}}</b>\n\n"
            "{description}{status_block}{promo_info}\n"
            f"{ic.CARD} <b>اختر الخطة:</b>"
        ),
        "bundle_card": (
            f"{ic.VIP} <b>{{title}}</b>\n\n"
            "{description}\n\n"
            "<blockquote><b>القنوات المشمولة:</b>\n{channels}</blockquote>"
            "{promo_info}\n"
            f"{ic.CARD} <b>اختر الخطة:</b>"
        ),
        "subscriptions": (
            f"{ic.KEY} <b>اشتراكاتك النشطة</b>\n\n"
            "<blockquote>{list}</blockquote>\n\n"
            "<i>اضغط على أي قناة لإنشاء رابط دعوة شخصي جديد أو للتجديد المبكر.</i>"
        ),
        "subscriptions_empty": (
            f"{ic.LOCK} <b>لا توجد اشتراكات نشطة بعد</b>\n\n"
            "افتح الكتالوج لاستعراض القنوات وباقات VIP المتاحة."
        ),
        "help": (
            f"{ic.HELP} <b>كيف يعمل البوت</b>\n\n"
            "<blockquote>"
            "1. افتح الكتالوج واختر قناة أو باقة VIP.\n"
            "2. اختر المدة وادفع باستخدام Telegram Stars.\n"
            "3. استلم رابط الدعوة الشخصي فوراً.\n"
            "4. يصلك تذكير قبل انتهاء الاشتراك بـ 24 ساعة."
            "</blockquote>\n\n"
            "<i>عند انتهاء الخطة يُغلق الوصول تلقائياً ويمكنك التجديد في أي وقت.</i>"
        ),
        "referral": (
            f"{ic.USER_PLUS} <b>برنامج الإحالات</b>\n\n"
            "<blockquote>{reward_text}</blockquote>\n\n"
            f"{ic.LINK} <b>رابطك الخاص:</b>\n<code>{{link}}</code>\n\n"
            f"{ic.BAR_CHART} <b>إحصائياتك:</b>\n"
            "• المدعوون: <b>{invited}</b>\n"
            "• المشترون: <b>{buyers}</b>\n"
            "• أيام المكافأة: <b>{earned_days}</b>"
        ),
        "promo": (
            f"{ic.TAG} <b>كود الخصم</b>\n\n"
            "{active_promo}"
            "أرسل كود الخصم في رسالة أدناه للحصول على خصم أو فترة تجريبية مجانية."
        ),
        "language": (
            f"{ic.GLOBE} <b>لغة الواجهة</b>\n\n"
            "اللغة الحالية: <b>{current_lang}</b>\n"
            "اختر لغتك المفضلة أدناه:"
        ),
        "payment_success": (
            f"{ic.VERIFIED} <b>تم الدفع بنجاح!</b>\n\n"
            "<blockquote>"
            f"{ic.LAYERS} الوصول: <b>{{title}}</b>\n"
            f"{ic.CALENDAR} نشط حتى: <b>{{expires_at}}</b>"
            "</blockquote>\n\n"
            f"{ic.LINK_SPARKLE} <b>رابط/روابط الدعوة:</b>\n{{links}}"
        ),
        "access_link": (
            f"{ic.LINK_SPARKLE} <b>دعوة شخصية — {{title}}</b>\n\n"
            "اضغط على الزر أدناه للانضمام — ستتم الموافقة على طلبك تلقائياً.\n"
            "<code>{link}</code>\n\n"
            f"<i>{ic.CLOCK} الرابط صالح لمدة 15 دقيقة ومخصص لحسابك فقط.</i>"
        ),
        "reminder": (
            f"{ic.REMINDER} <b>اشتراكك ينتهي قريباً</b>\n\n"
            "<blockquote>ينتهي وصولك إلى <b>{title}</b> خلال نحو <b>{days_left} يوم</b> ({expires_at}).</blockquote>\n\n"
            "جدّد مبكراً — تُضاف الأيام المتبقية تلقائياً."
        ),
        "join_declined": (
            f"{ic.BAN} <b>الوصول غير نشط</b>\n\n"
            "اشتراكك في <b>{title}</b> غير نشط أو منتهي الصلاحية. يرجى التجديد من الكتالوج."
        ),
        "expired_notice": (
            f"{ic.CLOCK} <b>انتهى الاشتراك</b>\n\n"
            "تم إغلاق الوصول إلى <b>{title}</b>. يمكنك التجديد في أي وقت من الزر أدناه."
        ),
        "nudge_checkout": (
            f"{ic.REMINDER} <b>أكمل عملية الدفع</b>\n\n"
            "<blockquote>كنت على بُعد خطوة واحدة من الوصول الفوري إلى <b>{title}</b> ({days} يوم · {stars} ⭐).</blockquote>"
            "{promo_note}\n\n"
            "اضغط أدناه لإتمام اشتراكك في لحظة."
        ),
        "nudge_winback": (
            f"{ic.GIFT_SOLID} <b>ننتظر عودتك إلى {{title}}!</b>\n\n"
            "<blockquote>انتهى اشتراكك مؤخراً وهناك محتوى جديد بانتظارك بالفعل.</blockquote>"
            "{promo_note}\n\n"
            "جدّد وصولك في أي وقت من الزر أدناه."
        ),
    },
}

# Clean button labels without duplicate Unicode emojis (TgAndroidIcons provides icon_custom_emoji_id)
DEFAULT_BUTTONS: dict[str, dict[str, str]] = {
    "ru": {
        "nav_catalog": "Каталог",
        "nav_subscriptions": "Мои подписки",
        "nav_promo": "Промокод",
        "nav_referral": "Рефералы",
        "nav_help": "Помощь",
        "nav_language": "Язык",
        "back_home": "Главное меню",
        "back_catalog": "К каталогу",
        "buy_tariff": "{days} дн. · {stars} ⭐",
        "buy_tariff_discount": "{days} дн. · {stars} ⭐ (вместо {old_stars})",
        "get_link": "{title}",
        "renew": "Продлить",
        "copy_ref": "Скопировать",
        "share_ref": "Поделиться",
        "apply_promo": "Ввести промокод",
        "remove_promo": "Убрать промокод",
        "join_channel": "Войти в канал",
    },
    "en": {
        "nav_catalog": "Catalog",
        "nav_subscriptions": "My Subscriptions",
        "nav_promo": "Promo Code",
        "nav_referral": "Referrals",
        "nav_help": "Help",
        "nav_language": "Language",
        "back_home": "Main Menu",
        "back_catalog": "Catalog",
        "buy_tariff": "{days}d · {stars} ⭐",
        "buy_tariff_discount": "{days}d · {stars} ⭐ (was {old_stars})",
        "get_link": "{title}",
        "renew": "Renew",
        "copy_ref": "Copy Link",
        "share_ref": "Share",
        "apply_promo": "Enter Promo Code",
        "remove_promo": "Remove Promo",
        "join_channel": "Join Channel",
    },
    "es": {
        "nav_catalog": "Catálogo",
        "nav_subscriptions": "Mis suscripciones",
        "nav_promo": "Código promo",
        "nav_referral": "Referidos",
        "nav_help": "Ayuda",
        "nav_language": "Idioma",
        "back_home": "Menú principal",
        "back_catalog": "Catálogo",
        "buy_tariff": "{days} d · {stars} ⭐",
        "buy_tariff_discount": "{days} d · {stars} ⭐ (antes {old_stars})",
        "get_link": "{title}",
        "renew": "Renovar",
        "copy_ref": "Copiar enlace",
        "share_ref": "Compartir",
        "apply_promo": "Usar código promo",
        "remove_promo": "Quitar código",
        "join_channel": "Entrar al canal",
    },
    "de": {
        "nav_catalog": "Katalog",
        "nav_subscriptions": "Meine Abos",
        "nav_promo": "Promocode",
        "nav_referral": "Empfehlungen",
        "nav_help": "Hilfe",
        "nav_language": "Sprache",
        "back_home": "Hauptmenü",
        "back_catalog": "Katalog",
        "buy_tariff": "{days} T. · {stars} ⭐",
        "buy_tariff_discount": "{days} T. · {stars} ⭐ (statt {old_stars})",
        "get_link": "{title}",
        "renew": "Verlängern",
        "copy_ref": "Kopieren",
        "share_ref": "Teilen",
        "apply_promo": "Promocode eingeben",
        "remove_promo": "Code entfernen",
        "join_channel": "Kanal beitreten",
    },
    "fr": {
        "nav_catalog": "Catalogue",
        "nav_subscriptions": "Mes abonnements",
        "nav_promo": "Code promo",
        "nav_referral": "Parrainage",
        "nav_help": "Aide",
        "nav_language": "Langue",
        "back_home": "Menu principal",
        "back_catalog": "Catalogue",
        "buy_tariff": "{days} j · {stars} ⭐",
        "buy_tariff_discount": "{days} j · {stars} ⭐ (au lieu de {old_stars})",
        "get_link": "{title}",
        "renew": "Renouveler",
        "copy_ref": "Copier",
        "share_ref": "Partager",
        "apply_promo": "Entrer un code promo",
        "remove_promo": "Retirer le code",
        "join_channel": "Rejoindre la chaîne",
    },
    "pt": {
        "nav_catalog": "Catálogo",
        "nav_subscriptions": "Assinaturas",
        "nav_promo": "Cupom",
        "nav_referral": "Indicações",
        "nav_help": "Ajuda",
        "nav_language": "Idioma",
        "back_home": "Menu principal",
        "back_catalog": "Catálogo",
        "buy_tariff": "{days} d · {stars} ⭐",
        "buy_tariff_discount": "{days} d · {stars} ⭐ (de {old_stars})",
        "get_link": "{title}",
        "renew": "Renovar",
        "copy_ref": "Copiar link",
        "share_ref": "Compartilhar",
        "apply_promo": "Usar cupom",
        "remove_promo": "Remover cupom",
        "join_channel": "Entrar no canal",
    },
    "id": {
        "nav_catalog": "Katalog",
        "nav_subscriptions": "Langganan Saya",
        "nav_promo": "Kode Promo",
        "nav_referral": "Referral",
        "nav_help": "Bantuan",
        "nav_language": "Bahasa",
        "back_home": "Menu Utama",
        "back_catalog": "Katalog",
        "buy_tariff": "{days} hari · {stars} ⭐",
        "buy_tariff_discount": "{days} hari · {stars} ⭐ (sebelumnya {old_stars})",
        "get_link": "{title}",
        "renew": "Perpanjang",
        "copy_ref": "Salin Tautan",
        "share_ref": "Bagikan",
        "apply_promo": "Masukkan Kode Promo",
        "remove_promo": "Hapus Promo",
        "join_channel": "Masuk Channel",
    },
    "ar": {
        "nav_catalog": "الكتالوج",
        "nav_subscriptions": "اشتراكاتي",
        "nav_promo": "كود خصم",
        "nav_referral": "الإحالات",
        "nav_help": "المساعدة",
        "nav_language": "اللغة",
        "back_home": "القائمة الرئيسية",
        "back_catalog": "الكتالوج",
        "buy_tariff": "{days} يوم · {stars} ⭐",
        "buy_tariff_discount": "{days} يوم · {stars} ⭐ (بدلاً من {old_stars})",
        "get_link": "{title}",
        "renew": "تجديد",
        "copy_ref": "نسخ الرابط",
        "share_ref": "مشاركة",
        "apply_promo": "إدخال كود خصم",
        "remove_promo": "إزالة الكود",
        "join_channel": "الانضمام للقناة",
    },
}

STRINGS: dict[str, dict[str, str]] = {
    "ru": {
        "cmd_start": "Открыть меню",
        "cmd_catalog": "Каталог каналов",
        "cmd_subs": "Мои подписки",
        "cmd_lang": "Сменить язык",
        "cmd_help": "Помощь",
        "cmd_cancel": "Отменить действие",
        "until": "до {date}",
        "from_price": "от {stars} ⭐",
        "days_left_short": "ост. {days} дн.",
        "join_named": "Войти · {title}",
        "active_sub_banner": f"\n<blockquote>{ic.VERIFIED} Ваша подписка активна до <b>{{date}}</b> — новая оплата продлит её.</blockquote>\n",
        "catalog_promo_note": f"\n\n{ic.TAG} Активный промокод: <b>{{code}}</b> ({{desc}})",
        "promo_retry_hint": "\n\n<i>Отправьте другой код или вернитесь назад.</i>",
        "invalid_channel": "Некорректный канал",
        "channel_unavailable": "Канал больше недоступен",
        "bundle_unavailable": "VIP-пакет больше недоступен",
        "invalid_tariff": "Некорректный тариф",
        "tariff_unavailable": "Этот тариф больше недоступен",
        "link_ready": "Ссылка готова",
        "link_create_failed": "Не удалось создать ссылку: {error}",
        "invoice_title": "Подписка — {title}",
        "invoice_desc": "Доступ на {days} дн.",
        "invoice_label": "{days} дней",
        "invoice_failed": "Не удалось открыть оплату. Попробуйте ещё раз позже.",
        "payment_verify_failed": "Платёж получен, но заказ не удалось проверить. Напишите владельцу бота.",
        "payment_link_failed": f"{ic.WARN} Оплата прошла, но ссылку создать не удалось. Сохраните чек и напишите владельцу.\n\n{{error}}",
        "sub_not_active": "Подписка не активна. Сначала оплатите доступ.",
        "channel_not_found": "Канал не найден.",
        "lang_saved": "Язык изменён: {lang}",
        "promo_active_line": f"{ic.TAG} Активный промокод: <b>{{code}}</b> ({{desc}})\n\n",
        "promo_applied_discount": f"{ic.VERIFIED} Промокод <b>{{code}}</b> применён ({{desc}})! Скидка уже учтена в тарифах.",
        "promo_applied_trial": f"{ic.PARTY} Промокод <b>{{code}}</b> активирован! Вы получили <b>{{days}} дн.</b> бесплатного доступа к <b>{{title}}</b> до <b>{{expires_at}}</b>.\n\n{{links}}",
        "promo_pick_channel": f"{ic.GIFT} Промокод <b>{{code}}</b> даёт <b>{{days}} дн.</b> бесплатного доступа! Выберите канал:",
        "promo_removed": "Промокод убран.",
        "promo_invalid": f"{ic.CLOSE_CIRCLE} Промокод не найден или недействителен.",
        "promo_expired": f"{ic.CLOCK} Срок действия этого промокода истёк.",
        "promo_exhausted": f"{ic.BAN} Лимит активаций этого промокода исчерпан.",
        "promo_already_used": f"{ic.INFO} Вы уже использовали этот промокод.",
        "promo_wrong_target": f"{ic.INFO} Активный промокод действует на другой канал или пакет.",
        "promo_percent_desc": "скидка {value}%",
        "promo_stars_desc": "скидка {value} ⭐",
        "promo_trial_desc": "{value} дн. бесплатно",
        "ref_disabled": "Реферальная программа сейчас отключена.",
        "ref_reward_days_text": f"{ic.GIFT} За первую покупку друга вы получаете <b>+{{days}} дн.</b> подписки.",
        "ref_reward_discount_text": f"{ic.TAG} Приглашённый друг получает скидку <b>{{percent}}%</b> на первую покупку.",
        "ref_reward_received": f"{ic.PARTY} Ваш приглашённый друг оформил подписку! Вам начислено <b>+{{days}} дн.</b> к <b>{{title}}</b> (до {{expires_at}}).",
        "ref_reward_promo_received": f"{ic.PARTY} Ваш приглашённый друг оформил подписку! Держите персональный промокод на <b>+{{days}} дн.</b> бесплатного доступа: <code>{{code}}</code>",
        "ref_welcome_applied": f"{ic.GIFT} Вы перешли по приглашению! Вам активирована скидка <b>{{percent}}%</b> на первую покупку.",
        "share_text": "Зацени закрытые каналы в этом боте!",
        "vip_badge": "VIP",
        "channel_badge": "",
        "free_activated": "Промокод покрыл 100%! Доступ активирован.",
        "cancelled": "Действие отменено.",
        "refund_notice": f"{ic.REFUND} Вам оформлен возврат <b>{{stars}} ⭐</b> по платежу.",
        "manual_grant_notice": f"{ic.GIFT} Вам выдан доступ к <b>{{title}}</b> на <b>{{days}} дн.</b> (до {{expires_at}}).",
        "nudge_promo_note": f"\n\n{ic.GIFT} Персональный бонус: скидка <b>{{percent}}%</b> (код <code>{{code}}</code>, действует {{hours}}ч) — уже применена к тарифам!",
        "nudge_cta_checkout": "Завершить оплату",
    },
    "en": {
        "cmd_start": "Open menu",
        "cmd_catalog": "Channels catalog",
        "cmd_subs": "My subscriptions",
        "cmd_lang": "Change language",
        "cmd_help": "Help",
        "cmd_cancel": "Cancel action",
        "until": "until {date}",
        "from_price": "from {stars} ⭐",
        "days_left_short": "{days}d left",
        "join_named": "Join · {title}",
        "active_sub_banner": f"\n<blockquote>{ic.VERIFIED} Your subscription is active until <b>{{date}}</b> — paying again extends it.</blockquote>\n",
        "catalog_promo_note": f"\n\n{ic.TAG} Active promo code: <b>{{code}}</b> ({{desc}})",
        "promo_retry_hint": "\n\n<i>Send another code or go back.</i>",
        "invalid_channel": "Invalid channel",
        "channel_unavailable": "Channel is no longer available",
        "bundle_unavailable": "VIP bundle is no longer available",
        "invalid_tariff": "Invalid plan",
        "tariff_unavailable": "This plan is no longer available",
        "link_ready": "Link ready",
        "link_create_failed": "Could not create invite link: {error}",
        "invoice_title": "Subscription — {title}",
        "invoice_desc": "Access for {days} day(s)",
        "invoice_label": "{days} days",
        "invoice_failed": "Could not open checkout. Please try again later.",
        "payment_verify_failed": "Payment received, but the order could not be verified. Please contact the bot owner.",
        "payment_link_failed": f"{ic.WARN} Payment succeeded, but the invite link could not be created. Save your receipt and contact the owner.\n\n{{error}}",
        "sub_not_active": "Subscription is not active. Please purchase access first.",
        "channel_not_found": "Channel not found.",
        "lang_saved": "Language changed: {lang}",
        "promo_active_line": f"{ic.TAG} Active promo code: <b>{{code}}</b> ({{desc}})\n\n",
        "promo_applied_discount": f"{ic.VERIFIED} Promo code <b>{{code}}</b> applied ({{desc}})! Discounts are reflected in plans.",
        "promo_applied_trial": f"{ic.PARTY} Promo code <b>{{code}}</b> activated! You got <b>{{days}} day(s)</b> of free access to <b>{{title}}</b> until <b>{{expires_at}}</b>.\n\n{{links}}",
        "promo_pick_channel": f"{ic.GIFT} Promo code <b>{{code}}</b> grants <b>{{days}} day(s)</b> of free access! Choose a channel:",
        "promo_removed": "Promo code removed.",
        "promo_invalid": f"{ic.CLOSE_CIRCLE} Promo code not found or invalid.",
        "promo_expired": f"{ic.CLOCK} This promo code has expired.",
        "promo_exhausted": f"{ic.BAN} This promo code has reached its usage limit.",
        "promo_already_used": f"{ic.INFO} You have already used this promo code.",
        "promo_wrong_target": f"{ic.INFO} Your active promo code applies to another item.",
        "promo_percent_desc": "{value}% off",
        "promo_stars_desc": "{value} ⭐ off",
        "promo_trial_desc": "{value} free day(s)",
        "ref_disabled": "The referral program is currently disabled.",
        "ref_reward_days_text": f"{ic.GIFT} When your friend makes their first purchase, you earn <b>+{{days}} bonus day(s)</b>.",
        "ref_reward_discount_text": f"{ic.TAG} Your invited friend receives <b>{{percent}}% off</b> their first purchase.",
        "ref_reward_received": f"{ic.PARTY} Your referred friend subscribed! You received <b>+{{days}} bonus day(s)</b> for <b>{{title}}</b> (until {{expires_at}}).",
        "ref_reward_promo_received": f"{ic.PARTY} Your referred friend subscribed! Here is your personal promo code for <b>+{{days}} free day(s)</b>: <code>{{code}}</code>",
        "ref_welcome_applied": f"{ic.GIFT} Welcome via referral! A <b>{{percent}}%</b> discount has been applied for your first purchase.",
        "share_text": "Check out the private channels in this bot!",
        "vip_badge": "VIP",
        "channel_badge": "",
        "free_activated": "Your promo code covered 100%! Access activated.",
        "cancelled": "Action cancelled.",
        "refund_notice": f"{ic.REFUND} A refund of <b>{{stars}} ⭐</b> has been issued for your payment.",
        "manual_grant_notice": f"{ic.GIFT} You have been granted access to <b>{{title}}</b> for <b>{{days}} day(s)</b> (until {{expires_at}}).",
        "nudge_promo_note": f"\n\n{ic.GIFT} Personal bonus: <b>{{percent}}% off</b> (code <code>{{code}}</code>, valid {{hours}}h) — already applied to your plans!",
        "nudge_cta_checkout": "Complete Checkout",
    },
    "es": {
        "cmd_start": "Abrir menú",
        "cmd_catalog": "Catálogo de canales",
        "cmd_subs": "Mis suscripciones",
        "cmd_lang": "Cambiar idioma",
        "cmd_help": "Ayuda",
        "cmd_cancel": "Cancelar acción",
        "until": "hasta {date}",
        "from_price": "desde {stars} ⭐",
        "days_left_short": "quedan {days} d",
        "join_named": "Entrar · {title}",
        "active_sub_banner": f"\n<blockquote>{ic.VERIFIED} Tu suscripción está activa hasta <b>{{date}}</b> — un nuevo pago la extenderá.</blockquote>\n",
        "catalog_promo_note": f"\n\n{ic.TAG} Código activo: <b>{{code}}</b> ({{desc}})",
        "promo_retry_hint": "\n\n<i>Envía otro código o vuelve atrás.</i>",
        "invalid_channel": "Canal inválido",
        "channel_unavailable": "El canal ya no está disponible",
        "bundle_unavailable": "El paquete VIP ya no está disponible",
        "invalid_tariff": "Tarifa inválida",
        "tariff_unavailable": "Esta tarifa ya no está disponible",
        "link_ready": "Enlace listo",
        "link_create_failed": "No se pudo crear el enlace: {error}",
        "invoice_title": "Suscripción — {title}",
        "invoice_desc": "Acceso por {days} día(s)",
        "invoice_label": "{days} días",
        "invoice_failed": "No se pudo abrir el pago. Inténtalo más tarde.",
        "payment_verify_failed": "Pago recibido, pero no se pudo verificar el pedido. Contacta al dueño del bot.",
        "payment_link_failed": f"{ic.WARN} Pago completado, pero no se pudo crear el enlace. Guarda el recibo y contacta al dueño.\n\n{{error}}",
        "sub_not_active": "La suscripción no está activa. Compra el acceso primero.",
        "channel_not_found": "Canal no encontrado.",
        "lang_saved": "Idioma cambiado: {lang}",
        "promo_active_line": f"{ic.TAG} Código activo: <b>{{code}}</b> ({{desc}})\n\n",
        "promo_applied_discount": f"{ic.VERIFIED} ¡Código <b>{{code}}</b> aplicado ({{desc}})! Los descuentos ya se muestran.",
        "promo_applied_trial": f"{ic.PARTY} ¡Código <b>{{code}}</b> activado! Obtuviste <b>{{days}} día(s)</b> gratis en <b>{{title}}</b> hasta <b>{{expires_at}}</b>.\n\n{{links}}",
        "promo_pick_channel": f"{ic.GIFT} El código <b>{{code}}</b> otorga <b>{{days}} día(s)</b> gratis. Elige un canal:",
        "promo_removed": "Código promocional quitado.",
        "promo_invalid": f"{ic.CLOSE_CIRCLE} Código promocional no encontrado o inválido.",
        "promo_expired": f"{ic.CLOCK} Este código promocional ha vencido.",
        "promo_exhausted": f"{ic.BAN} Se alcanzó el límite de usos de este código.",
        "promo_already_used": f"{ic.INFO} Ya has usado este código promocional.",
        "promo_wrong_target": f"{ic.INFO} Tu código activo aplica a otro canal o paquete.",
        "promo_percent_desc": "{value}% de descuento",
        "promo_stars_desc": "{value} ⭐ de descuento",
        "promo_trial_desc": "{value} día(s) gratis",
        "ref_disabled": "El programa de referidos está desactivado.",
        "ref_reward_days_text": f"{ic.GIFT} Cuando tu amigo compre por primera vez, ganas <b>+{{days}} día(s) extra</b>.",
        "ref_reward_discount_text": f"{ic.TAG} Tu amigo recibe un <b>{{percent}}% de descuento</b> en su primera compra.",
        "ref_reward_received": f"{ic.PARTY} ¡Tu amigo se suscribió! Recibiste <b>+{{days}} día(s)</b> en <b>{{title}}</b> (hasta {{expires_at}}).",
        "ref_reward_promo_received": f"{ic.PARTY} ¡Tu amigo se suscribió! Aquí tienes tu código personal de <b>+{{days}} día(s)</b> gratis: <code>{{code}}</code>",
        "ref_welcome_applied": f"{ic.GIFT} ¡Llegaste por invitación! Tienes <b>{{percent}}%</b> de descuento en tu primera compra.",
        "share_text": "¡Mira estos canales privados en este bot!",
        "vip_badge": "VIP",
        "channel_badge": "",
        "free_activated": "¡El código cubrió el 100%! Acceso activado.",
        "cancelled": "Acción cancelada.",
        "refund_notice": f"{ic.REFUND} Se ha emitido un reembolso de <b>{{stars}} ⭐</b>.",
        "manual_grant_notice": f"{ic.GIFT} Has recibido acceso a <b>{{title}}</b> por <b>{{days}} día(s)</b> (hasta {{expires_at}}).",
        "nudge_promo_note": f"\n\n{ic.GIFT} Bono personal: <b>{{percent}}% de descuento</b> (código <code>{{code}}</code>, válido {{hours}}h) — ¡ya aplicado a tus tarifas!",
        "nudge_cta_checkout": "Completar pago",
    },
    "de": {
        "cmd_start": "Menü öffnen",
        "cmd_catalog": "Kanalkatalog",
        "cmd_subs": "Meine Abos",
        "cmd_lang": "Sprache ändern",
        "cmd_help": "Hilfe",
        "cmd_cancel": "Aktion abbrechen",
        "until": "bis {date}",
        "from_price": "ab {stars} ⭐",
        "days_left_short": "noch {days} T.",
        "join_named": "Beitreten · {title}",
        "active_sub_banner": f"\n<blockquote>{ic.VERIFIED} Dein Abo ist aktiv bis <b>{{date}}</b> — eine neue Zahlung verlängert es.</blockquote>\n",
        "catalog_promo_note": f"\n\n{ic.TAG} Aktiver Code: <b>{{code}}</b> ({{desc}})",
        "promo_retry_hint": "\n\n<i>Sende einen anderen Code oder gehe zurück.</i>",
        "invalid_channel": "Ungültiger Kanal",
        "channel_unavailable": "Kanal ist nicht mehr verfügbar",
        "bundle_unavailable": "VIP-Paket ist nicht mehr verfügbar",
        "invalid_tariff": "Ungültiger Tarif",
        "tariff_unavailable": "Dieser Tarif ist nicht mehr verfügbar",
        "link_ready": "Link bereit",
        "link_create_failed": "Einladungslink konnte nicht erstellt werden: {error}",
        "invoice_title": "Abo — {title}",
        "invoice_desc": "Zugang für {days} Tag(e)",
        "invoice_label": "{days} Tage",
        "invoice_failed": "Zahlung konnte nicht geöffnet werden. Bitte später erneut versuchen.",
        "payment_verify_failed": "Zahlung erhalten, aber Bestellung konnte nicht geprüft werden. Bitte Bot-Besitzer kontaktieren.",
        "payment_link_failed": f"{ic.WARN} Zahlung erfolgreich, aber Link konnte nicht erstellt werden. Beleg speichern und Besitzer kontaktieren.\n\n{{error}}",
        "sub_not_active": "Abo ist nicht aktiv. Bitte zuerst Zugang kaufen.",
        "channel_not_found": "Kanal nicht gefunden.",
        "lang_saved": "Sprache geändert: {lang}",
        "promo_active_line": f"{ic.TAG} Aktiver Code: <b>{{code}}</b> ({{desc}})\n\n",
        "promo_applied_discount": f"{ic.VERIFIED} Promocode <b>{{code}}</b> aktiviert ({{desc}})! Rabatte werden angezeigt.",
        "promo_applied_trial": f"{ic.PARTY} Promocode <b>{{code}}</b> aktiviert! Du hast <b>{{days}} Tag(e)</b> gratis für <b>{{title}}</b> bis <b>{{expires_at}}</b>.\n\n{{links}}",
        "promo_pick_channel": f"{ic.GIFT} Promocode <b>{{code}}</b> gewährt <b>{{days}} Tag(e)</b> gratis! Wähle einen Kanal:",
        "promo_removed": "Promocode entfernt.",
        "promo_invalid": f"{ic.CLOSE_CIRCLE} Promocode nicht gefunden oder ungültig.",
        "promo_expired": f"{ic.CLOCK} Dieser Promocode ist abgelaufen.",
        "promo_exhausted": f"{ic.BAN} Das Nutzungslimit dieses Promocodes ist erreicht.",
        "promo_already_used": f"{ic.INFO} Du hast diesen Promocode bereits verwendet.",
        "promo_wrong_target": f"{ic.INFO} Dein aktiver Promocode gilt für ein anderes Angebot.",
        "promo_percent_desc": "{value}% Rabatt",
        "promo_stars_desc": "{value} ⭐ Rabatt",
        "promo_trial_desc": "{value} Gratistag(e)",
        "ref_disabled": "Das Empfehlungsprogramm ist derzeit deaktiviert.",
        "ref_reward_days_text": f"{ic.GIFT} Beim ersten Kauf deines Freundes erhältst du <b>+{{days}} Bonustag(e)</b>.",
        "ref_reward_discount_text": f"{ic.TAG} Dein eingeladener Freund erhält <b>{{percent}}% Rabatt</b> auf den ersten Kauf.",
        "ref_reward_received": f"{ic.PARTY} Dein Freund hat abonniert! Du hast <b>+{{days}} Bonustag(e)</b> für <b>{{title}}</b> erhalten (bis {{expires_at}}).",
        "ref_reward_promo_received": f"{ic.PARTY} Dein Freund hat abonniert! Dein persönlicher Code für <b>+{{days}} Gratistag(e)</b>: <code>{{code}}</code>",
        "ref_welcome_applied": f"{ic.GIFT} Willkommen über Einladung! <b>{{percent}}%</b> Rabatt für deinen ersten Kauf aktiviert.",
        "share_text": "Schau dir diese privaten Kanäle im Bot an!",
        "vip_badge": "VIP",
        "channel_badge": "",
        "free_activated": "Promocode deckt 100% ab! Zugang aktiviert.",
        "cancelled": "Aktion abgebrochen.",
        "refund_notice": f"{ic.REFUND} Eine Erstattung von <b>{{stars}} ⭐</b> wurde durchgeführt.",
        "manual_grant_notice": f"{ic.GIFT} Du hast Zugang zu <b>{{title}}</b> für <b>{{days}} Tag(e)</b> erhalten (bis {{expires_at}}).",
        "nudge_promo_note": f"\n\n{ic.GIFT} Persönlicher Bonus: <b>{{percent}}% Rabatt</b> (Code <code>{{code}}</code>, {{hours}} Std. gültig) — bereits angewendet!",
        "nudge_cta_checkout": "Zahlung abschließen",
    },
    "fr": {
        "cmd_start": "Ouvrir le menu",
        "cmd_catalog": "Catalogue des chaînes",
        "cmd_subs": "Mes abonnements",
        "cmd_lang": "Changer de langue",
        "cmd_help": "Aide",
        "cmd_cancel": "Annuler l'action",
        "until": "jusqu'au {date}",
        "from_price": "dès {stars} ⭐",
        "days_left_short": "{days} j rest.",
        "join_named": "Rejoindre · {title}",
        "active_sub_banner": f"\n<blockquote>{ic.VERIFIED} Votre abonnement est actif jusqu'au <b>{{date}}</b> — un nouvel achat le prolonge.</blockquote>\n",
        "catalog_promo_note": f"\n\n{ic.TAG} Code promo actif : <b>{{code}}</b> ({{desc}})",
        "promo_retry_hint": "\n\n<i>Envoyez un autre code ou revenez en arrière.</i>",
        "invalid_channel": "Chaîne invalide",
        "channel_unavailable": "Cette chaîne n'est plus disponible",
        "bundle_unavailable": "Ce pack VIP n'est plus disponible",
        "invalid_tariff": "Tarif invalide",
        "tariff_unavailable": "Ce tarif n'est plus disponible",
        "link_ready": "Lien prêt",
        "link_create_failed": "Impossible de créer le lien d'invitation : {error}",
        "invoice_title": "Abonnement — {title}",
        "invoice_desc": "Accès pendant {days} jour(s)",
        "invoice_label": "{days} jours",
        "invoice_failed": "Impossible d'ouvrir le paiement. Veuillez réessayer plus tard.",
        "payment_verify_failed": "Paiement reçu, mais la commande n'a pas pu être vérifiée. Contactez le propriétaire du bot.",
        "payment_link_failed": f"{ic.WARN} Paiement réussi, mais le lien n'a pas pu être créé. Gardez le reçu et contactez le propriétaire.\n\n{{error}}",
        "sub_not_active": "Abonnement inactif. Achetez d'abord l'accès.",
        "channel_not_found": "Chaîne introuvable.",
        "lang_saved": "Langue modifiée : {lang}",
        "promo_active_line": f"{ic.TAG} Code promo actif : <b>{{code}}</b> ({{desc}})\n\n",
        "promo_applied_discount": f"{ic.VERIFIED} Code <b>{{code}}</b> appliqué ({{desc}}) ! Les réductions s'affichent dans les tarifs.",
        "promo_applied_trial": f"{ic.PARTY} Code <b>{{code}}</b> activé ! Vous avez reçu <b>{{days}} jour(s)</b> gratuits pour <b>{{title}}</b> jusqu'au <b>{{expires_at}}</b>.\n\n{{links}}",
        "promo_pick_channel": f"{ic.GIFT} Le code <b>{{code}}</b> offre <b>{{days}} jour(s)</b> gratuits ! Choisissez une chaîne :",
        "promo_removed": "Code promo retiré.",
        "promo_invalid": f"{ic.CLOSE_CIRCLE} Code promo introuvable ou invalide.",
        "promo_expired": f"{ic.CLOCK} Ce code promo a expiré.",
        "promo_exhausted": f"{ic.BAN} La limite d'utilisation de ce code est atteinte.",
        "promo_already_used": f"{ic.INFO} Vous avez déjà utilisé ce code promo.",
        "promo_wrong_target": f"{ic.INFO} Votre code promo s'applique à une autre offre.",
        "promo_percent_desc": "-{value}%",
        "promo_stars_desc": "-{value} ⭐",
        "promo_trial_desc": "{value} jour(s) gratuit(s)",
        "ref_disabled": "Le programme de parrainage est actuellement désactivé.",
        "ref_reward_days_text": f"{ic.GIFT} Lors du premier achat de votre ami, vous gagnez <b>+{{days}} jour(s) bonus</b>.",
        "ref_reward_discount_text": f"{ic.TAG} Votre ami reçoit <b>{{percent}}% de réduction</b> sur son premier achat.",
        "ref_reward_received": f"{ic.PARTY} Votre filleul s'est abonné ! Vous avez reçu <b>+{{days}} jour(s)</b> sur <b>{{title}}</b> (jusqu'au {{expires_at}}).",
        "ref_reward_promo_received": f"{ic.PARTY} Votre filleul s'est abonné ! Voici votre code personnel de <b>+{{days}} jour(s)</b> gratuits : <code>{{code}}</code>",
        "ref_welcome_applied": f"{ic.GIFT} Bienvenue via parrainage ! <b>{{percent}}%</b> de réduction activés pour votre premier achat.",
        "share_text": "Découvre ces chaînes privées dans ce bot !",
        "vip_badge": "VIP",
        "channel_badge": "",
        "free_activated": "Le code couvre 100% ! Accès activé.",
        "cancelled": "Action annulée.",
        "refund_notice": f"{ic.REFUND} Un remboursement de <b>{{stars}} ⭐</b> a été effectué.",
        "manual_grant_notice": f"{ic.GIFT} Vous avez reçu l'accès à <b>{{title}}</b> pendant <b>{{days}} jour(s)</b> (jusqu'au {{expires_at}}).",
        "nudge_promo_note": f"\n\n{ic.GIFT} Bonus personnel : <b>-{{percent}}%</b> (code <code>{{code}}</code>, valable {{hours}}h) — déjà appliqué aux tarifs !",
        "nudge_cta_checkout": "Finaliser le paiement",
    },
    "pt": {
        "cmd_start": "Abrir menu",
        "cmd_catalog": "Catálogo de canais",
        "cmd_subs": "Minhas assinaturas",
        "cmd_lang": "Mudar idioma",
        "cmd_help": "Ajuda",
        "cmd_cancel": "Cancelar ação",
        "until": "até {date}",
        "from_price": "a partir de {stars} ⭐",
        "days_left_short": "restam {days} d",
        "join_named": "Entrar · {title}",
        "active_sub_banner": f"\n<blockquote>{ic.VERIFIED} Sua assinatura está ativa até <b>{{date}}</b> — um novo pagamento a estende.</blockquote>\n",
        "catalog_promo_note": f"\n\n{ic.TAG} Cupom ativo: <b>{{code}}</b> ({{desc}})",
        "promo_retry_hint": "\n\n<i>Envie outro cupom ou volte atrás.</i>",
        "invalid_channel": "Canal inválido",
        "channel_unavailable": "Canal não está mais disponível",
        "bundle_unavailable": "Pacote VIP não está mais disponível",
        "invalid_tariff": "Plano inválido",
        "tariff_unavailable": "Este plano não está mais disponível",
        "link_ready": "Link pronto",
        "link_create_failed": "Não foi possível criar o link de convite: {error}",
        "invoice_title": "Assinatura — {title}",
        "invoice_desc": "Acesso por {days} dia(s)",
        "invoice_label": "{days} dias",
        "invoice_failed": "Não foi possível abrir o pagamento. Tente novamente mais tarde.",
        "payment_verify_failed": "Pagamento recebido, mas não foi possível verificar o pedido. Contate o dono do bot.",
        "payment_link_failed": f"{ic.WARN} Pagamento concluído, mas não foi possível gerar o link. Guarde o comprovante e contate o dono.\n\n{{error}}",
        "sub_not_active": "Assinatura inativa. Adquira o acesso primeiro.",
        "channel_not_found": "Canal não encontrado.",
        "lang_saved": "Idioma alterado: {lang}",
        "promo_active_line": f"{ic.TAG} Cupom ativo: <b>{{code}}</b> ({{desc}})\n\n",
        "promo_applied_discount": f"{ic.VERIFIED} Cupom <b>{{code}}</b> aplicado ({{desc}})! Os descontos já aparecem nos planos.",
        "promo_applied_trial": f"{ic.PARTY} Cupom <b>{{code}}</b> ativado! Você ganhou <b>{{days}} dia(s)</b> grátis em <b>{{title}}</b> até <b>{{expires_at}}</b>.\n\n{{links}}",
        "promo_pick_channel": f"{ic.GIFT} O cupom <b>{{code}}</b> dá <b>{{days}} dia(s)</b> grátis! Escolha um canal:",
        "promo_removed": "Cupom removido.",
        "promo_invalid": f"{ic.CLOSE_CIRCLE} Cupom não encontrado ou inválido.",
        "promo_expired": f"{ic.CLOCK} Este cupom expirou.",
        "promo_exhausted": f"{ic.BAN} O limite de usos deste cupom foi atingido.",
        "promo_already_used": f"{ic.INFO} Você já usou este cupom.",
        "promo_wrong_target": f"{ic.INFO} Seu cupom ativo vale para outro canal ou pacote.",
        "promo_percent_desc": "{value}% de desconto",
        "promo_stars_desc": "{value} ⭐ de desconto",
        "promo_trial_desc": "{value} dia(s) grátis",
        "ref_disabled": "O programa de indicação está desativado.",
        "ref_reward_days_text": f"{ic.GIFT} Quando seu amigo fizer a primeira compra, você ganha <b>+{{days}} dia(s) bônus</b>.",
        "ref_reward_discount_text": f"{ic.TAG} Seu amigo ganha <b>{{percent}}% de desconto</b> na primeira compra.",
        "ref_reward_received": f"{ic.PARTY} Seu amigo assinou! Você recebeu <b>+{{days}} dia(s)</b> em <b>{{title}}</b> (até {{expires_at}}).",
        "ref_reward_promo_received": f"{ic.PARTY} Seu amigo assinou! Aqui está seu cupom pessoal de <b>+{{days}} dia(s)</b> grátis: <code>{{code}}</code>",
        "ref_welcome_applied": f"{ic.GIFT} Bem-vindo por indicação! <b>{{percent}}%</b> de desconto ativado na sua primeira compra.",
        "share_text": "Confira esses canais privados neste bot!",
        "vip_badge": "VIP",
        "channel_badge": "",
        "free_activated": "O cupom cobriu 100%! Acesso ativado.",
        "cancelled": "Ação cancelada.",
        "refund_notice": f"{ic.REFUND} Um reembolso de <b>{{stars}} ⭐</b> foi emitido.",
        "manual_grant_notice": f"{ic.GIFT} Você recebeu acesso a <b>{{title}}</b> por <b>{{days}} dia(s)</b> (até {{expires_at}}).",
        "nudge_promo_note": f"\n\n{ic.GIFT} Bônus pessoal: <b>{{percent}}% de desconto</b> (cupom <code>{{code}}</code>, válido {{hours}}h) — já aplicado aos planos!",
        "nudge_cta_checkout": "Finalizar pagamento",
    },
    "id": {
        "cmd_start": "Buka menu",
        "cmd_catalog": "Katalog channel",
        "cmd_subs": "Langganan saya",
        "cmd_lang": "Ganti bahasa",
        "cmd_help": "Bantuan",
        "cmd_cancel": "Batalkan aksi",
        "until": "hingga {date}",
        "from_price": "mulai {stars} ⭐",
        "days_left_short": "sisa {days} hari",
        "join_named": "Masuk · {title}",
        "active_sub_banner": f"\n<blockquote>{ic.VERIFIED} Langganan Anda aktif hingga <b>{{date}}</b> — pembayaran baru akan memperpanjangnya.</blockquote>\n",
        "catalog_promo_note": f"\n\n{ic.TAG} Kode promo aktif: <b>{{code}}</b> ({{desc}})",
        "promo_retry_hint": "\n\n<i>Kirim kode lain atau kembali.</i>",
        "invalid_channel": "Channel tidak valid",
        "channel_unavailable": "Channel sudah tidak tersedia",
        "bundle_unavailable": "Paket VIP sudah tidak tersedia",
        "invalid_tariff": "Paket tidak valid",
        "tariff_unavailable": "Paket ini sudah tidak tersedia",
        "link_ready": "Tautan siap",
        "link_create_failed": "Gagal membuat tautan undangan: {error}",
        "invoice_title": "Langganan — {title}",
        "invoice_desc": "Akses selama {days} hari",
        "invoice_label": "{days} hari",
        "invoice_failed": "Gagal membuka pembayaran. Silakan coba lagi nanti.",
        "payment_verify_failed": "Pembayaran diterima, tetapi pesanan gagal diverifikasi. Hubungi pemilik bot.",
        "payment_link_failed": f"{ic.WARN} Pembayaran berhasil, tetapi tautan undangan gagal dibuat. Simpan bukti pembayaran dan hubungi pemilik.\n\n{{error}}",
        "sub_not_active": "Langganan tidak aktif. Silakan beli akses terlebih dahulu.",
        "channel_not_found": "Channel tidak ditemukan.",
        "lang_saved": "Bahasa diubah: {lang}",
        "promo_active_line": f"{ic.TAG} Kode promo aktif: <b>{{code}}</b> ({{desc}})\n\n",
        "promo_applied_discount": f"{ic.VERIFIED} Kode promo <b>{{code}}</b> diterapkan ({{desc}})! Diskon sudah diterapkan pada daftar paket.",
        "promo_applied_trial": f"{ic.PARTY} Kode promo <b>{{code}}</b> diaktifkan! Anda mendapat <b>{{days}} hari</b> akses gratis ke <b>{{title}}</b> hingga <b>{{expires_at}}</b>.\n\n{{links}}",
        "promo_pick_channel": f"{ic.GIFT} Kode promo <b>{{code}}</b> memberikan <b>{{days}} hari</b> akses gratis! Pilih channel:",
        "promo_removed": "Kode promo dihapus.",
        "promo_invalid": f"{ic.CLOSE_CIRCLE} Kode promo tidak ditemukan atau tidak valid.",
        "promo_expired": f"{ic.CLOCK} Kode promo ini sudah kedaluwarsa.",
        "promo_exhausted": f"{ic.BAN} Batas penggunaan kode promo ini sudah habis.",
        "promo_already_used": f"{ic.INFO} Anda sudah pernah menggunakan kode promo ini.",
        "promo_wrong_target": f"{ic.INFO} Kode promo aktif Anda berlaku untuk item lain.",
        "promo_percent_desc": "diskon {value}%",
        "promo_stars_desc": "diskon {value} ⭐",
        "promo_trial_desc": "{value} hari gratis",
        "ref_disabled": "Program referral sedang dinonaktifkan.",
        "ref_reward_days_text": f"{ic.GIFT} Saat teman Anda melakukan pembelian pertama, Anda mendapat <b>+{{days}} hari bonus</b>.",
        "ref_reward_discount_text": f"{ic.TAG} Teman yang diundang mendapat diskon <b>{{percent}}%</b> untuk pembelian pertama.",
        "ref_reward_received": f"{ic.PARTY} Teman referral Anda berlangganan! Anda menerima <b>+{{days}} hari bonus</b> untuk <b>{{title}}</b> (hingga {{expires_at}}).",
        "ref_reward_promo_received": f"{ic.PARTY} Teman referral Anda berlangganan! Ini kode promo pribadi Anda untuk <b>+{{days}} hari gratis</b>: <code>{{code}}</code>",
        "ref_welcome_applied": f"{ic.GIFT} Selamat datang melalui referral! Diskon <b>{{percent}}%</b> telah diaktifkan untuk pembelian pertama Anda.",
        "share_text": "Lihat channel privat di bot ini!",
        "vip_badge": "VIP",
        "channel_badge": "",
        "free_activated": "Kode promo menanggung 100%! Akses diaktifkan.",
        "cancelled": "Aksi dibatalkan.",
        "refund_notice": f"{ic.REFUND} Pengembalian dana sebesar <b>{{stars}} ⭐</b> telah diproses untuk pembayaran Anda.",
        "manual_grant_notice": f"{ic.GIFT} Anda diberi akses ke <b>{{title}}</b> selama <b>{{days}} hari</b> (hingga {{expires_at}}).",
        "nudge_promo_note": f"\n\n{ic.GIFT} Bonus pribadi: <b>diskon {{percent}}%</b> (kode <code>{{code}}</code>, berlaku {{hours}} jam) — sudah diterapkan pada paket Anda!",
        "nudge_cta_checkout": "Selesaikan Pembayaran",
    },
    "ar": {
        "cmd_start": "فتح القائمة",
        "cmd_catalog": "كتالوج القنوات",
        "cmd_subs": "اشتراكاتي",
        "cmd_lang": "تغيير اللغة",
        "cmd_help": "المساعدة",
        "cmd_cancel": "إلغاء الإجراء",
        "until": "حتى {date}",
        "from_price": "من {stars} ⭐",
        "days_left_short": "المتبقي {days} يوم",
        "join_named": "دخول · {title}",
        "active_sub_banner": f"\n<blockquote>{ic.VERIFIED} اشتراكك نشط حتى <b>{{date}}</b> — الدفع مرة أخرى يمدّده تلقائياً.</blockquote>\n",
        "catalog_promo_note": f"\n\n{ic.TAG} كود الخصم النشط: <b>{{code}}</b> ({{desc}})",
        "promo_retry_hint": "\n\n<i>أرسل كوداً آخر أو عُد.</i>",
        "invalid_channel": "قناة غير صالحة",
        "channel_unavailable": "القناة لم تعد متاحة",
        "bundle_unavailable": "باقة VIP لم تعد متاحة",
        "invalid_tariff": "خطة غير صالحة",
        "tariff_unavailable": "هذه الخطة لم تعد متاحة",
        "link_ready": "الرابط جاهز",
        "link_create_failed": "تعذّر إنشاء رابط الدعوة: {error}",
        "invoice_title": "اشتراك — {title}",
        "invoice_desc": "وصول لمدة {days} يوم",
        "invoice_label": "{days} يوم",
        "invoice_failed": "تعذّر فتح نافذة الدفع. يرجى المحاولة لاحقاً.",
        "payment_verify_failed": "تم استلام الدفع، لكن تعذّر التحقق من الطلب. يرجى التواصل مع مالك البوت.",
        "payment_link_failed": f"{ic.WARN} تم الدفع بنجاح، لكن تعذّر إنشاء رابط الدعوة. احتفظ بالإيصال وتواصل مع المالك.\n\n{{error}}",
        "sub_not_active": "الاشتراك غير نشط. يرجى شراء الوصول أولاً.",
        "channel_not_found": "القناة غير موجودة.",
        "lang_saved": "تم تغيير اللغة: {lang}",
        "promo_active_line": f"{ic.TAG} كود الخصم النشط: <b>{{code}}</b> ({{desc}})\n\n",
        "promo_applied_discount": f"{ic.VERIFIED} تم تفعيل الكود <b>{{code}}</b> ({{desc}})! تم تطبيق الخصم على الخطط.",
        "promo_applied_trial": f"{ic.PARTY} تم تفعيل الكود <b>{{code}}</b>! حصلت على <b>{{days}} يوم</b> مجاناً في <b>{{title}}</b> حتى <b>{{expires_at}}</b>.\n\n{{links}}",
        "promo_pick_channel": f"{ic.GIFT} يمنحك الكود <b>{{code}}</b> وصولاً مجانياً لمدة <b>{{days}} يوم</b>! اختر قناة:",
        "promo_removed": "تمت إزالة كود الخصم.",
        "promo_invalid": f"{ic.CLOSE_CIRCLE} كود الخصم غير موجود أو غير صالح.",
        "promo_expired": f"{ic.CLOCK} انتهت صلاحية كود الخصم هذا.",
        "promo_exhausted": f"{ic.BAN} تم استنفاد الحد الأقصى لاستخدام هذا الكود.",
        "promo_already_used": f"{ic.INFO} لقد استخدمت كود الخصم هذا مسبقاً.",
        "promo_wrong_target": f"{ic.INFO} كود الخصم النشط ينطبق على قناة أو باقة أخرى.",
        "promo_percent_desc": "خصم {value}%",
        "promo_stars_desc": "خصم {value} ⭐",
        "promo_trial_desc": "{value} يوم مجاني",
        "ref_disabled": "برنامج الإحالات معطّل حالياً.",
        "ref_reward_days_text": f"{ic.GIFT} عند أول عملية شراء لصديقك، تحصل على <b>\u200e+{{days}} يوم مكافأة</b>.",
        "ref_reward_discount_text": f"{ic.TAG} يحصل صديقك المدعو على خصم <b>{{percent}}%</b> على أول عملية شراء.",
        "ref_reward_received": f"{ic.PARTY} اشترك صديقك المدعو! تمت إضافة <b>\u200e+{{days}} يوم مكافأة</b> إلى <b>{{title}}</b> (حتى {{expires_at}}).",
        "ref_reward_promo_received": f"{ic.PARTY} اشترك صديقك المدعو! إليك كودك الشخصي للحصول على <b>\u200e+{{days}} يوم مجاني</b>: <code>{{code}}</code>",
        "ref_welcome_applied": f"{ic.GIFT} أهلاً بك عبر الدعوة! تم تفعيل خصم <b>{{percent}}%</b> لأول عملية شراء لك.",
        "share_text": "اطّلع على القنوات الخاصة في هذا البوت!",
        "vip_badge": "VIP",
        "channel_badge": "",
        "free_activated": "غطّى كود الخصم 100%! تم تفعيل الوصول.",
        "cancelled": "تم إلغاء الإجراء.",
        "refund_notice": f"{ic.REFUND} تم استرداد <b>{{stars}} ⭐</b> من دفعتك.",
        "manual_grant_notice": f"{ic.GIFT} تم منحك وصولاً إلى <b>{{title}}</b> لمدة <b>{{days}} يوم</b> (حتى {{expires_at}}).",
        "nudge_promo_note": f"\n\n{ic.GIFT} مكافأة شخصية: <b>خصم {{percent}}%</b> (الكود <code>{{code}}</code>، صالح لمدة {{hours}} ساعة) — تم تطبيقه تلقائياً على الخطط!",
        "nudge_cta_checkout": "إكمال الدفع",
    },
}


class _SafeDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def normalize_lang(code: str | None, default: str = DEFAULT_LANG) -> str:
    """Resolve a Telegram IETF language tag into one of the supported languages (defaulting to EN)."""
    fallback = default if default in LANGUAGES else DEFAULT_LANG
    if not code:
        return fallback
    base = str(code).strip().lower().split("-", 1)[0].split("_", 1)[0]
    if base in LANGUAGES:
        return base
    if base == "in":  # Legacy ISO 639-1 code for Indonesian used by older Android clients
        return "id"
    if base in {"be", "kk", "ky", "uz", "tg", "uk"}:
        return "ru"
    return fallback


def safe_format(template: str, **kwargs: Any) -> str:
    """Format placeholders without ever crashing on stray braces or unknown keys."""
    try:
        return template.format_map(_SafeDict(kwargs))
    except ValueError:
        result = template
        for key, value in kwargs.items():
            result = result.replace("{" + key + "}", str(value))
        return result


def tr(lang: str, key: str, /, **kwargs: Any) -> str:
    """Return a built-in localized system string."""
    lang = lang if lang in LANGUAGES else DEFAULT_LANG
    template = STRINGS.get(lang, STRINGS[DEFAULT_LANG]).get(key) or STRINGS[DEFAULT_LANG].get(key, key)
    return safe_format(template, **kwargs) if kwargs else template


def default_screen_text(lang: str, screen_key: str) -> str:
    lang = lang if lang in LANGUAGES else DEFAULT_LANG
    return DEFAULT_SCREENS.get(lang, DEFAULT_SCREENS[DEFAULT_LANG]).get(screen_key, "")


def default_button_text(lang: str, button_key: str) -> str:
    lang = lang if lang in LANGUAGES else DEFAULT_LANG
    return DEFAULT_BUTTONS.get(lang, DEFAULT_BUTTONS[DEFAULT_LANG]).get(button_key, button_key)


def format_date(timestamp: int, lang: str = DEFAULT_LANG) -> str:
    """Format a UTC Unix timestamp cleanly for the given language."""
    dt = datetime.fromtimestamp(int(timestamp), UTC)
    if lang in {"en", "ar"}:
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    return dt.strftime("%d.%m.%Y %H:%M UTC")
