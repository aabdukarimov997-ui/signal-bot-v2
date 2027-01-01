from typing import TYPE_CHECKING

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from bot.models.tariff import SignalTariff

if TYPE_CHECKING:
    from bot.services.pricing_service import Price

# ─── Main Menu (Reply Keyboard) ───────────────────────────────────────


def main_menu_kb(is_admin: bool = False, quiz_enabled: bool = False) -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="📈 Signal kanal"), KeyboardButton(text="📚 Darslar")],
        [KeyboardButton(text="👤 Hisobim"), KeyboardButton(text="👥 Referal")],
        [KeyboardButton(text="☎️ Yordam"), KeyboardButton(text="🌐 Ijtimoiy tarmoqlar")],
    ]
    if quiz_enabled:
        keyboard.append([KeyboardButton(text="🎯 Viktorina")])
    if is_admin:
        keyboard.append([KeyboardButton(text="🚀 Start")])
        keyboard.append([KeyboardButton(text="📢 E'lon")])
        keyboard.append([KeyboardButton(text="🔐 Admin panel")])
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


# ─── Signal Tariffs (Inline) ──────────────────────────────────────────


def tariff_selection_kb(
    tariffs: list[SignalTariff],
    prices: dict[str, "Price"] | None = None,
) -> InlineKeyboardMarkup:
    """Tariflar tugmalari. prices berilsa — chegirma hisoblangan narx ko'rsatiladi."""
    prices = prices or {}
    buttons = [
        [
            InlineKeyboardButton(
                text=f"{t.label} — {prices[t.id].button_label() if t.id in prices else f'${float(t.price):.0f}'}",
                callback_data=f"tariff_{t.id}",
            )
        ]
        for t in tariffs
    ]
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back_main")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ─── Payment Method Selection ─────────────────────────────────────────


def payment_method_kb(tariff_id: str, enabled_methods: set[str] | None = None) -> InlineKeyboardMarkup:
    if enabled_methods is None:
        enabled_methods = {"visa", "card", "tron", "bnb", "ton"}
    buttons = []
    if "crypto_pay" in enabled_methods:
        buttons.append([InlineKeyboardButton(text="Crypto Pay: qulay invoice", callback_data=f"cpay_{tariff_id}")])
    if "visa" in enabled_methods:
        buttons.append([InlineKeyboardButton(text="💳 Visa karta", callback_data=f"visa_{tariff_id}")])
    if "card" in enabled_methods:
        buttons.append([InlineKeyboardButton(text="💳 UZCARD/HUMO", callback_data=f"card_{tariff_id}")])
    if "tron" in enabled_methods:
        buttons.append([InlineKeyboardButton(text="🔗 TRON TRC20 (USDT)", callback_data=f"tron_{tariff_id}")])
    if "bnb" in enabled_methods:
        buttons.append([InlineKeyboardButton(text="🟡 BNB BEP20 (USDT)", callback_data=f"bnb_{tariff_id}")])
    if "ton" in enabled_methods:
        buttons.append([InlineKeyboardButton(text="💎 TON (USDT)", callback_data=f"toncoin_{tariff_id}")])
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back_tariffs")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ─── Visa Payment ────────────────────────────────────────────────────


def visa_payment_kb(tariff_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📤 Skrinshot yuborish", callback_data=f"upload_visa_{tariff_id}")],
            [InlineKeyboardButton(text="🔄 Kursni yangilash", callback_data=f"refresh_visa_{tariff_id}")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"pay_method_{tariff_id}")],
        ]
    )


# ─── Stars Invoice ────────────────────────────────────────────────────


def stars_invoice_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back_tariffs")],
        ]
    )


# ─── Card Payment ────────────────────────────────────────────────────


def card_payment_kb(tariff_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📤 Chek yuborish", callback_data=f"upload_check_{tariff_id}")],
            [InlineKeyboardButton(text="🔄 Kursni yangilash", callback_data=f"refresh_card_{tariff_id}")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"pay_method_{tariff_id}")],
        ]
    )


# ─── TRON TRC20 Payment ──────────────────────────────────────────────


def tron_payment_kb(tariff_id: str, payment_id: str | None = None) -> InlineKeyboardMarkup:
    buttons = []
    if payment_id:
        buttons.append(
            [InlineKeyboardButton(text="🔄 To'lovni tekshirish", callback_data=f"check_crypto_{payment_id}")]
        )
    buttons.append([InlineKeyboardButton(text="Rasmiy TronLink wallet", url="https://www.tronlink.org/")])
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"pay_method_{tariff_id}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ─── BNB BEP20 Payment ───────────────────────────────────────────────


def bnb_payment_kb(tariff_id: str, payment_id: str | None = None) -> InlineKeyboardMarkup:
    buttons = []
    if payment_id:
        buttons.append(
            [InlineKeyboardButton(text="🔄 To'lovni tekshirish", callback_data=f"check_crypto_{payment_id}")]
        )
    buttons.append([InlineKeyboardButton(text="Rasmiy Trust Wallet", url="https://trustwallet.com/")])
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"pay_method_{tariff_id}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ─── TON Payment ────────────────────────────────────────────────────


def toncoin_payment_kb(tariff_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📤 Skrinshot yuborish", callback_data=f"upload_toncoin_{tariff_id}")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"pay_method_{tariff_id}")],
        ]
    )


# ─── Check Uploaded ──────────────────────────────────────────────────


def check_uploaded_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back_main")],
        ]
    )


# ─── Cancel Upload (FSM exit) ────────────────────────────────────────


def cancel_upload_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="cancel_upload")],
        ]
    )


# ─── Course Channels Links ────────────────────────────────────────────


def course_channels_kb(channels: list[dict]) -> InlineKeyboardMarkup:
    """Inline keyboard with URL buttons for each course channel."""
    buttons = []
    for ch in channels:
        buttons.append([InlineKeyboardButton(text=f"📚 {ch['name']}", url=ch["link"])])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ─── Admin Approval Buttons ──────────────────────────────────────────


def admin_approval_kb(payment_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Qabul qilindi", callback_data=f"approve_{payment_id}"),
                InlineKeyboardButton(text="❌ Pul tushmadi", callback_data=f"reject_{payment_id}"),
            ],
        ]
    )


# ─── Social Media ────────────────────────────────────────────────────


def social_kb(
    instagram: str = "",
    twitter: str = "",
    youtube: str = "",
    website: str = "",
    free_channel: str = "",
) -> InlineKeyboardMarkup:
    def ensure_url(val: str) -> str:
        if val.startswith("@"):
            return f"https://t.me/{val[1:]}"
        if val.startswith("/"):
            return f"https://t.me/{val[1:]}"
        if val and not val.startswith("http"):
            return f"https://{val}"
        return val

    buttons = []
    if instagram:
        buttons.append([InlineKeyboardButton(text="📷 Instagram", url=ensure_url(instagram))])
    if twitter:
        buttons.append([InlineKeyboardButton(text="🐦 Twitter (X)", url=ensure_url(twitter))])
    if youtube:
        buttons.append([InlineKeyboardButton(text="▶️ YouTube", url=ensure_url(youtube))])
    if website:
        buttons.append([InlineKeyboardButton(text="🌐 Website", url=ensure_url(website))])
    if free_channel:
        buttons.append([InlineKeyboardButton(text="🆓 Bepul kanal", url=ensure_url(free_channel))])
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back_main")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ─── Admin Panel ─────────────────────────────────────────────────────


def admin_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💳 To'lovlar", callback_data="admin_payments"),
                InlineKeyboardButton(text="💬 Xabarlar", callback_data="admin_contacts"),
            ],
            [InlineKeyboardButton(text="📊 Tariflar", callback_data="admin_tariffs")],
            [InlineKeyboardButton(text="🚀 VIP Signal xabari", callback_data="admin_signal_content")],
            [InlineKeyboardButton(text="📚 Darslar xabari", callback_data="admin_course_content")],
            [InlineKeyboardButton(text="📢 Kanalga e'lon", callback_data="admin_channel_announce")],
            [InlineKeyboardButton(text="📤 Obunachilarga xabar yuborish", callback_data="admin_broadcast")],
            [
                InlineKeyboardButton(text="👥 Foydalanuvchilar", callback_data="admin_users"),
                InlineKeyboardButton(text="📈 Statistika", callback_data="admin_stats"),
            ],
            [InlineKeyboardButton(text="🔗 Ijtimoiy tarmoqlar", callback_data="admin_social")],
            [InlineKeyboardButton(text="💰 To'lov usullari", callback_data="admin_payment_methods")],
            [InlineKeyboardButton(text="📢 Marketing", callback_data="admin_marketing")],
            [InlineKeyboardButton(text="🎯 Viktorina", callback_data="admin_quiz")],
            [InlineKeyboardButton(text="📝 Blog post", callback_data="admin_blog_post")],
            [InlineKeyboardButton(text="📊 Diagnostika", callback_data="admin_diagnostic")],
            [InlineKeyboardButton(text="📱 Mini App / Oldingi rejim", callback_data="admin_interface")],
            [InlineKeyboardButton(text="⚙️ Sozlamalar", callback_data="admin_settings")],
            [InlineKeyboardButton(text="❓ Yordam", callback_data="admin_help")],
            [InlineKeyboardButton(text="⬅️ Chiqish", callback_data="back_main")],
        ]
    )


# ─── Help / Contact ─────────────────────────────────────────────────


def help_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💬 Xabar yuborish", callback_data="contact_send")],
        ]
    )


# ─── Admin Contact Message ──────────────────────────────────────────


def admin_contact_messages_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📩 Faqat o'qilmaganlar", callback_data="admin_contacts")],
            [InlineKeyboardButton(text="📜 Barcha xabarlar", callback_data="admin_contacts_all")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="admin_back")],
        ]
    )


def admin_back_kb(callback_data: str = "admin_back") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data=callback_data)],
        ]
    )


def admin_signal_content_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📝 Xabar matnini o'zgartirish", callback_data="admin_signal_msg")],
            [InlineKeyboardButton(text="💰 Narx o'zgartirish", callback_data="admin_signal_price")],
            [InlineKeyboardButton(text="🖼 Rasm o'zgartirish", callback_data="admin_signal_img")],
            [InlineKeyboardButton(text="🎬 Video o'zgartirish", callback_data="admin_signal_vid")],
            [InlineKeyboardButton(text="🗑 Rasm/Video o'chirish", callback_data="admin_signal_media_del")],
            [InlineKeyboardButton(text="👁 Ko'rish (preview)", callback_data="admin_signal_preview")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="admin_back")],
        ]
    )


def admin_course_content_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Xabar + Rasm + Video", callback_data="admin_course_combo")],
            [InlineKeyboardButton(text="📝 Nomi/tavsifini o'zgartirish", callback_data="admin_course_desc")],
            [InlineKeyboardButton(text="💰 Narx o'zgartirish", callback_data="admin_course_price")],
            [InlineKeyboardButton(text="👁 Ko'rish (preview)", callback_data="admin_course_preview")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="admin_back")],
        ]
    )


def admin_payment_methods_kb(enabled_methods: set[str], crypto_auto: bool = True) -> InlineKeyboardMarkup:
    methods = [
        ("visa", "💳 Visa", "visa"),
        ("card", "💳 UZCARD/HUMO", "card"),
        ("tron", "🔗 TRON TRC20", "tron"),
        ("bnb", "🟡 BNB BEP20", "bnb"),
        ("ton", "💎 TON", "ton"),
        ("stars", "⭐ Telegram Stars", "stars"),
    ]
    buttons = []
    for method_id, label, callback_key in methods:
        status = "✅" if method_id in enabled_methods else "❌"
        buttons.append(
            [
                InlineKeyboardButton(
                    text=f"{status} {label}",
                    callback_data=f"toggle_pay_{callback_key}",
                )
            ]
        )
    auto_label = "🤖 Blokcheyn tekshiruvi: " + ("✅ Yoqilgan" if crypto_auto else "❌ O'chirilgan")
    buttons.append([InlineKeyboardButton(text=auto_label, callback_data="toggle_crypto_auto")])
    buttons.append([InlineKeyboardButton(text="🩺 Hamyon sozlamalarini tekshirish", callback_data="crypto_diag")])
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="admin_back")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def skip_channel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="➡️ O'tkazib yuborish", callback_data="skip_tariff_channel")],
        ]
    )


def admin_tariffs_kb(tariffs: list[SignalTariff]) -> InlineKeyboardMarkup:
    buttons = []
    for t in tariffs:
        row = [
            InlineKeyboardButton(
                text=f"{'✅' if t.is_active else '❌'} {t.label} — ${float(t.price):.0f}",
                callback_data=f"admin_tariff_{t.id}",
            ),
            InlineKeyboardButton(
                text="✏️",
                callback_data=f"edit_tariff_{t.id}",
            ),
        ]
        buttons.append(row)
    buttons.append([InlineKeyboardButton(text="➕ Yangi tarif", callback_data="admin_add_tariff")])
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="admin_back")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def admin_social_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📷 Instagram", callback_data="admin_social_instagram")],
            [InlineKeyboardButton(text="🐦 Twitter (X)", callback_data="admin_social_twitter")],
            [InlineKeyboardButton(text="▶️ YouTube", callback_data="admin_social_youtube")],
            [InlineKeyboardButton(text="🌐 Website", callback_data="admin_social_website")],
            [InlineKeyboardButton(text="🆓 Bepul kanal", callback_data="admin_social_free")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="admin_back")],
        ]
    )


# ─── Course Tariffs (Inline) ─────────────────────────────────────────


def course_tariff_selection_kb(
    tariffs: list[SignalTariff],
    prices: dict[str, "Price"] | None = None,
) -> InlineKeyboardMarkup:
    """Darslar tariflari tugmalari. prices berilsa — chegirma hisoblangan narx ko'rsatiladi."""
    prices = prices or {}
    buttons = [
        [
            InlineKeyboardButton(
                text=f"{t.name} — {prices[t.id].button_label() if t.id in prices else f'${float(t.price):.0f}'}",
                callback_data=f"course_tariff_{t.id}",
            )
        ]
        for t in tariffs
    ]
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back_main")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def course_payment_method_kb(tariff_id: str, enabled_methods: set[str] | None = None) -> InlineKeyboardMarkup:
    if enabled_methods is None:
        enabled_methods = {"stars", "card", "tron", "bnb", "ton"}
    buttons = []
    if "crypto_pay" in enabled_methods:
        buttons.append([InlineKeyboardButton(text="Crypto Pay: qulay invoice", callback_data=f"cpay_{tariff_id}")])
    if "stars" in enabled_methods:
        buttons.append([InlineKeyboardButton(text="⭐ Telegram Stars", callback_data=f"course_stars_{tariff_id}")])
    if "card" in enabled_methods:
        buttons.append([InlineKeyboardButton(text="💳 Karta orqali", callback_data=f"course_card_{tariff_id}")])
    if "tron" in enabled_methods:
        buttons.append([InlineKeyboardButton(text="🔗 TRON TRC20 (USDT)", callback_data=f"course_tron_{tariff_id}")])
    if "bnb" in enabled_methods:
        buttons.append([InlineKeyboardButton(text="🟡 BNB BEP20 (USDT)", callback_data=f"course_bnb_{tariff_id}")])
    if "ton" in enabled_methods:
        buttons.append([InlineKeyboardButton(text="💎 TON (USDT)", callback_data=f"course_toncoin_{tariff_id}")])
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back_course_tariffs")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def course_card_payment_kb(tariff_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📤 Chek yuborish", callback_data=f"course_upload_check_{tariff_id}")],
            [InlineKeyboardButton(text="🔄 Kursni yangilash", callback_data=f"refresh_course_card_{tariff_id}")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"course_pay_method_{tariff_id}")],
        ]
    )


def course_tron_payment_kb(tariff_id: str, payment_id: str | None = None) -> InlineKeyboardMarkup:
    buttons = []
    if payment_id:
        buttons.append(
            [InlineKeyboardButton(text="🔄 To'lovni tekshirish", callback_data=f"check_crypto_{payment_id}")]
        )
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"course_pay_method_{tariff_id}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def course_bnb_payment_kb(tariff_id: str, payment_id: str | None = None) -> InlineKeyboardMarkup:
    buttons = []
    if payment_id:
        buttons.append(
            [InlineKeyboardButton(text="🔄 To'lovni tekshirish", callback_data=f"check_crypto_{payment_id}")]
        )
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"course_pay_method_{tariff_id}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def course_toncoin_payment_kb(tariff_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📤 Skrinshot yuborish", callback_data=f"course_upload_toncoin_{tariff_id}")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"course_pay_method_{tariff_id}")],
        ]
    )
