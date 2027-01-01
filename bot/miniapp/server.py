"""Authenticated adapter to the SAME Dispatcher/FSM as Telegram polling.

Bot replies still reach Telegram. A task-local session middleware mirrors only
replies to the authenticated private chat, so existing handlers are not forked.
Callback payloads must have been issued to this user by the bot; arbitrary
callback injection (especially admin/payment callbacks) is not accepted.
"""

import asyncio
import contextlib
import hashlib
import hmac
import logging
import os
import secrets
import time
from io import BytesIO
from urllib.parse import urlencode
from collections import OrderedDict
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.methods import (
    AnswerCallbackQuery,
    DeleteMessage,
    EditMessageCaption,
    EditMessageReplyMarkup,
    EditMessageText,
    SendAnimation,
    SendDocument,
    SendInvoice,
    SendMessage,
    SendPhoto,
    SendVideo,
)
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    Chat,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
)
from aiohttp import web
from pydantic import ValidationError
from sqlalchemy import select

from bot.config import settings
from bot.database.session import get_session
from bot.miniapp.auth import validate_init_data
from bot.models.payment import Payment
from bot.services.interface_service import interface_mode
from bot.services.pricing_service import build_price
from bot.services.quiz_service import is_quiz_enabled
from bot.services.referral_service import get_referral_count, get_referral_link
from bot.services.settings_service import get_admin_ids, get_setting
from bot.services.subscription_service import get_all_tariffs
from bot.services.user_service import get_or_create_user

STATIC = Path(__file__).parent / "static"
logger = logging.getLogger(__name__)
MAX_UPLOAD = 8 * 1024 * 1024


@dataclass
class Conversation:
    telegram_id: int
    touched: float = field(default_factory=time.monotonic)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    messages: OrderedDict = field(default_factory=OrderedDict)
    cards: list = field(default_factory=list)
    alerts: list = field(default_factory=list)
    pending: list = field(default_factory=list)
    admin: bool = False
    next_id: int = 1_000_000
    media: dict = field(default_factory=dict)


current: ContextVar[Conversation | None] = ContextVar("miniapp_conversation", default=None)
# True only for trusted server-side uploads that must reach Telegram for a real file_id.
bypass: ContextVar[bool] = ContextVar("miniapp_bypass", default=False)
# Replies from background handlers (paid invoice, scheduler) go to the Mini App inbox
# only while the user recently had the Mini App open.
INBOX_WINDOW = 300.0
MEDIA_METHODS = (SendPhoto, SendVideo, SendDocument, SendAnimation)
MEDIA_CACHE_BYTES = 48 * 1024 * 1024
CONTENT_TYPES = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "gif": "image/gif",
    "mp4": "video/mp4",
    "m4v": "video/mp4",
    "mov": "video/quicktime",
    "webm": "video/webm",
}


def is_invoice_url(url: str) -> bool:
    return url.startswith(("https://t.me/$", "https://t.me/invoice/"))


def _media_signature(file_id: str) -> str:
    key = hmac.new(settings.BOT_TOKEN.encode(), b"miniapp-media", hashlib.sha256).digest()
    return hmac.new(key, file_id.encode(), hashlib.sha256).hexdigest()


def media_url(media: dict) -> str:
    query = urlencode({"file_id": media["file_id"], "sig": _media_signature(media["file_id"])})
    return f"/miniapp/api/media?{query}"


def _sniff_content_type(content: bytes) -> str:
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    if content[4:8] == b"ftyp":
        return "video/mp4"
    if content.startswith(b"\x1aE\xdf\xa3"):
        return "video/webm"
    return "application/octet-stream"


def _method_media(method) -> dict | None:
    if isinstance(method, SendPhoto):
        photo = method.photo
        if isinstance(photo, str):
            file_id = photo
        elif isinstance(photo, (list, tuple)) and photo:
            file_id = getattr(photo[-1], "file_id", None)
        else:
            file_id = getattr(photo, "file_id", None)
        return {"type": "photo", "file_id": file_id} if isinstance(file_id, str) and file_id else None
    for cls, attr, kind in (
        (SendVideo, "video", "video"),
        (SendAnimation, "animation", "video"),
        (SendDocument, "document", "document"),
    ):
        if isinstance(method, cls):
            media = getattr(method, attr, None)
            file_id = getattr(media, "file_id", media if isinstance(media, str) else None)
            return {"type": kind, "file_id": file_id} if isinstance(file_id, str) and file_id else None
    return None


def serialize_message(message: Message, text: str | None = None, media: dict | None = None) -> dict:
    rows = []
    markup = message.reply_markup
    inline = getattr(markup, "inline_keyboard", None) or []
    for row in inline:
        buttons = []
        for button in row:
            if button.callback_data:
                buttons.append({"text": button.text, "callback": button.callback_data})
            elif button.url:
                if is_invoice_url(button.url):
                    buttons.append({"text": button.text, "invoice": button.url})
                else:
                    buttons.append({"text": button.text, "url": button.url})
            elif button.web_app:
                buttons.append({"text": button.text, "url": button.web_app.url})
            elif button.pay:
                buttons.append({"text": "⭐ Telegram chatida to'lash", "native": True})
        if buttons:
            rows.append(buttons)
    return {
        "id": message.message_id,
        # Synthetic Mini App replies already carry handler HTML; Telegram API messages do not.
        "text": text if text is not None else (message.html_text or message.html_caption or ""),
        "buttons": rows,
        "media": bool(message.photo or message.video or message.document or message.animation),
        "invoice": bool(message.invoice),
    } | ({"media": {"type": media["type"], "url": media_url(media)}} if media else {})


def _target_chat_id(method) -> int | None:
    chat_id = getattr(method, "chat_id", None)
    if isinstance(chat_id, Chat):
        return chat_id.id
    return chat_id if isinstance(chat_id, int) else None


def _media_text(method) -> str:
    caption = getattr(method, "caption", None)
    return caption if caption else "📎 Fayl Mini App ichida ko'rsatildi."


def _synthetic_message(
    conversation: Conversation, chat_id: int, *, text: str, reply_markup=None, message_id: int | None = None
) -> Message:
    if message_id is None:
        conversation.next_id += 1
        message_id = conversation.next_id
    # Message.reply_markup accepts inline keyboards only; reply keyboards never show in cards.
    if not isinstance(reply_markup, InlineKeyboardMarkup):
        reply_markup = None
    return Message(
        message_id=message_id,
        date=datetime.now(UTC),
        chat=Chat(id=chat_id, type="private"),
        text=text,
        reply_markup=reply_markup,
    )


def _remember(
    conversation: Conversation,
    message: Message,
    *,
    background: bool = False,
    text: str | None = None,
    media: dict | None = None,
) -> None:
    conversation.messages[message.message_id] = (message, conversation.admin)
    conversation.messages.move_to_end(message.message_id)
    while len(conversation.messages) > 60:
        conversation.messages.popitem(last=False)
    if media:
        conversation.media[message.message_id] = media
    card = serialize_message(message, text, media or conversation.media.get(message.message_id))
    if background:
        conversation.pending.append(card)
        while len(conversation.pending) > 50:
            conversation.pending.pop(0)
        return
    for index, existing in enumerate(conversation.cards):
        if existing["id"] == message.message_id:
            conversation.cards[index] = card
            break
    else:
        conversation.cards.append(card)


async def _invoice_message(bot: Bot, conversation: Conversation, method: SendInvoice, chat_id: int, background: bool):
    try:
        link = await bot.create_invoice_link(
            title=method.title,
            description=method.description or method.title,
            payload=method.payload,
            provider_token=method.provider_token or "",
            currency=method.currency,
            prices=method.prices,
        )
    except Exception:
        logger.exception("Mini App: invoice link creation failed")
        message = _synthetic_message(
            conversation, chat_id, text="❌ To'lov havolasini yaratib bo'lmadi. Keyinroq urinib ko'ring."
        )
        _remember(conversation, message, background=background, text=message.text)
        return message
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⭐ Telegram Stars orqali to'lash", url=link)]]
    )
    text = f"🧾 <b>{method.title}</b>\n\n{method.description or ''}\n\nTo'lovni quyidagi tugma orqali yakunlang."
    message = _synthetic_message(conversation, chat_id, text=text, reply_markup=keyboard)
    _remember(conversation, message, background=background, text=text)
    return message


async def mirror_requests(conversations: OrderedDict, make_request, bot: Bot, method):
    """Keep Mini App conversations off Telegram: synthesize replies instead of sending chat messages."""
    if bypass.get():
        return await make_request(bot, method)
    conversation = current.get()
    background = conversation is None
    chat_id = _target_chat_id(method)
    if conversation is None and chat_id is not None:
        active = conversations.get(chat_id)
        if active is not None and time.monotonic() - active.touched <= INBOX_WINDOW:
            conversation = active
            background = True
    if isinstance(method, AnswerCallbackQuery):
        # A synthetic callback has no Telegram query ID. Acknowledge locally only.
        if conversation is None:
            return await make_request(bot, method)
        if method.text:
            conversation.alerts.append(method.text)
        return True
    if conversation is None or chat_id != conversation.telegram_id:
        return await make_request(bot, method)
    raw_text = None
    if isinstance(method, SendMessage):
        raw_text = method.text or ""
        message = _synthetic_message(conversation, chat_id, text=raw_text, reply_markup=method.reply_markup)
    elif isinstance(method, MEDIA_METHODS):
        raw_text = _media_text(method)
        message = _synthetic_message(conversation, chat_id, text=raw_text, reply_markup=method.reply_markup)
        _remember(conversation, message, background=background, text=raw_text, media=_method_media(method))
        return message
    elif isinstance(method, SendInvoice):
        return await _invoice_message(bot, conversation, method, chat_id, background)
    elif isinstance(method, EditMessageText):
        raw_text = method.text or ""
        message = _synthetic_message(
            conversation,
            chat_id,
            text=raw_text,
            reply_markup=method.reply_markup,
            message_id=method.message_id,
        )
    elif isinstance(method, EditMessageCaption):
        raw_text = method.caption or ""
        message = _synthetic_message(
            conversation,
            chat_id,
            text=raw_text,
            reply_markup=method.reply_markup,
            message_id=method.message_id,
        )
    elif isinstance(method, EditMessageReplyMarkup):
        previous = conversation.messages.get(method.message_id)
        raw_text = (previous[0].text if previous else None) or ""
        message = _synthetic_message(
            conversation,
            chat_id,
            text=raw_text,
            reply_markup=method.reply_markup,
            message_id=method.message_id,
        )
    elif isinstance(method, DeleteMessage):
        conversation.messages.pop(method.message_id, None)
        conversation.media.pop(method.message_id, None)
        conversation.cards = [card for card in conversation.cards if card["id"] != method.message_id]
        return True
    elif method.__api_method__.startswith("Send"):
        raw_text = "📎"
        message = _synthetic_message(
            conversation, chat_id, text=raw_text, reply_markup=getattr(method, "reply_markup", None)
        )
    else:
        return await make_request(bot, method)
    _remember(conversation, message, background=background, text=raw_text)
    return message


@web.middleware
async def errors(request, handler):
    try:
        response = await handler(request)
    except web.HTTPException as exc:
        if "/api/" not in request.path:
            raise
        response = web.json_response({"error": exc.text}, status=exc.status)
    except Exception:
        logger.exception("Mini App request failed: %s", request.path)
        response = web.json_response(
            {"error": "Xatolik yuz berdi. Qayta urinib ko'ring yoki bot chatini oching."}, status=500
        )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if "/api/" in request.path:
        response.headers["Cache-Control"] = "no-store"
    return response


class MiniApp:
    def __init__(self, bot: Bot | None, dispatcher: Dispatcher | None):
        self.bot = bot
        self.dispatcher = dispatcher
        self.conversations: OrderedDict[int, Conversation] = OrderedDict()
        self.media_cache: OrderedDict[str, tuple[bytes, str]] = OrderedDict()
        if bot:
            bot.session.middleware(self._mirror)

    async def _mirror(self, make_request, bot: Bot, method):
        return await mirror_requests(self.conversations, make_request, bot, method)

    async def authenticate(self, request):
        if self.bot is None or self.dispatcher is None:
            raise web.HTTPServiceUnavailable(text="Bot ishga tushmagan.")
        try:
            tg_user = validate_init_data(request.headers.get("X-Telegram-Init-Data", ""), settings.BOT_TOKEN)
        except (ValueError, TypeError, ValidationError) as exc:
            logger.warning("Mini App auth failed: %s", str(exc).splitlines()[0][:160])
            raise web.HTTPUnauthorized(text="Telegram orqali qayta oching.") from None
        user = await get_or_create_user(tg_user.id, tg_user.full_name, tg_user.username)
        if user.is_banned:
            raise web.HTTPForbidden(text="Hisob bloklangan.")
        admin = tg_user.id in await get_admin_ids()
        if await interface_mode() != "miniapp" and not admin:
            raise web.HTTPForbidden(text="Mini App o'chirilgan. Botning oldingi menyusidan foydalaning.")
        return tg_user, user, admin

    def conversation(self, user_id: int) -> Conversation:
        now = time.monotonic()
        for key, value in list(self.conversations.items()):
            if now - value.touched > 3600 and not value.lock.locked():
                del self.conversations[key]
        if user_id not in self.conversations:
            if len(self.conversations) >= 1000:
                victim = next((k for k, v in self.conversations.items() if not v.lock.locked()), None)
                if victim is None:
                    raise web.HTTPTooManyRequests(text="Server band. Keyinroq urinib ko'ring.")
                del self.conversations[victim]
            self.conversations[user_id] = Conversation(user_id)
        result = self.conversations[user_id]
        self.conversations.move_to_end(user_id)
        result.touched = now
        return result

    async def status(self, request):
        """No account data or credentials: diagnose old deployments/wrong services."""
        return web.json_response(
            {
                "status": "ok",
                "service": "signal-bot-v2",
                "miniapp": True,
                "runtime": "bot" if self.bot is not None and self.dispatcher is not None else "preview",
                "revision": os.environ.get("RAILWAY_GIT_COMMIT_SHA", "unknown"),
            },
            headers={"Cache-Control": "no-store"},
        )

    async def media(self, request):
        file_id = request.query.get("file_id", "").strip()
        sig = request.query.get("sig", "")
        if not file_id or not hmac.compare_digest(sig, _media_signature(file_id)):
            raise web.HTTPForbidden(text="Media havolasi noto'g'ri.")
        if self.bot is None:
            raise web.HTTPServiceUnavailable(text="Bot ishga tushmagan.")
        cached = self.media_cache.get(file_id)
        if cached is not None:
            self.media_cache.move_to_end(file_id)
            content, content_type = cached
        else:
            try:
                tg_file = await self.bot.get_file(file_id)
                buffer = BytesIO()
                await self.bot.download_file(tg_file.file_path, destination=buffer)
                content = buffer.getvalue()
            except Exception as exc:
                logger.warning("Mini App media fetch failed: %s", str(exc).splitlines()[0][:160])
                raise web.HTTPNotFound(text="Faylni yuklab bo'lmadi.") from None
            ext = (tg_file.file_path or "").rsplit(".", 1)[-1].lower()
            content_type = CONTENT_TYPES.get(ext) or _sniff_content_type(content)
            if len(content) <= MEDIA_CACHE_BYTES:
                self.media_cache[file_id] = (content, content_type)
                while sum(len(item[0]) for item in self.media_cache.values()) > MEDIA_CACHE_BYTES:
                    self.media_cache.popitem(last=False)
        total = len(content)
        start, end, status = 0, total - 1, 200
        range_header = request.headers.get("Range", "")
        if range_header.startswith("bytes=") and total:
            first, _, last = range_header[6:].split(",", 1)[0].partition("-")
            try:
                if first:
                    start = int(first)
                    end = min(int(last), total - 1) if last else total - 1
                elif last:
                    start = max(0, total - int(last))
                if start > end or start >= total:
                    raise ValueError
            except ValueError:
                raise web.HTTPRequestRangeNotSatisfiable(headers={"Content-Range": f"bytes */{total}"}) from None
            status = 206
        headers = {
            "Accept-Ranges": "bytes",
            "Content-Type": content_type,
            "Cache-Control": "private, max-age=3600",
        }
        if status == 206:
            headers["Content-Range"] = f"bytes {start}-{end}/{total}"
        return web.Response(status=status, body=content[start : end + 1], headers=headers)

    async def inbox(self, request):
        tg_user, user, admin = await self.authenticate(request)
        conversation = self.conversation(tg_user.id)
        cards = conversation.pending
        conversation.pending = []
        return web.json_response({"cards": cards})

    async def bootstrap(self, request):
        tg_user, user, admin = await self.authenticate(request)
        tariffs = []
        for product in ("signal", "course"):
            for tariff in await get_all_tariffs(product):
                price = await build_price(user.id, float(tariff.price), product)
                tariffs.append(
                    {
                        "id": tariff.id,
                        "name": tariff.name,
                        "duration": tariff.duration_display,
                        "product": product,
                        "price": price.final,
                        "base": price.base,
                        "discount": price.discount_percent,
                    }
                )
        now = datetime.now(UTC)
        subscriptions = []
        async with get_session() as session:
            from bot.models.subscription import Subscription
            from bot.models.tariff import SignalTariff

            sub_rows = await session.execute(
                select(Subscription, SignalTariff.product_type)
                .outerjoin(SignalTariff, Subscription.tariff_id == SignalTariff.id)
                .where(Subscription.user_id == user.id)
                .order_by(Subscription.end_date.desc())
                .limit(50)
            )
            for sub, product in sub_rows:
                end = sub.end_date.replace(tzinfo=UTC) if sub.end_date.tzinfo is None else sub.end_date
                subscriptions.append(
                    {
                        "end": end.isoformat(),
                        "product": product,
                        "active": sub.status == "active" and end > now,
                        "days": max(0, (end - now).days),
                    }
                )
            rows = (
                (
                    await session.execute(
                        select(Payment).where(Payment.user_id == user.id).order_by(Payment.created_at.desc()).limit(10)
                    )
                )
                .scalars()
                .all()
            )
            payments = [
                {
                    "amount": float(p.amount),
                    "currency": p.currency,
                    "status": p.status,
                    "method": p.payment_method,
                    "date": p.created_at.isoformat(),
                }
                for p in rows
            ]
        me = await self.bot.get_me()
        return web.json_response(
            {
                "project": await get_setting("project_name") or "Signal Club",
                "user": {
                    "name": tg_user.first_name,
                    "id": tg_user.id,
                    "admin": admin,
                    "bonus": user.referral_bonus_days or 0,
                },
                "tariffs": tariffs,
                "subscriptions": subscriptions,
                "payments": payments,
                "referrals": await get_referral_count(user.id),
                "referralLink": await get_referral_link(me.username, tg_user.id),
                "botUrl": f"https://t.me/{me.username}",
                "quiz": await is_quiz_enabled(),
                "mode": await interface_mode(),
            }
        )

    async def check_role_change(self, conversation, tg_user, admin):
        if conversation.admin and not admin:
            state = self.dispatcher.fsm.get_context(bot=self.bot, chat_id=tg_user.id, user_id=tg_user.id)
            await state.clear()
            conversation.messages.clear()
            conversation.admin = False
            raise web.HTTPForbidden(text="Admin huquqi o'zgargan. Bo'limni qayta oching.")

    async def action(self, request):
        tg_user, user, admin = await self.authenticate(request)
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError
        except (ValueError, TypeError):
            raise web.HTTPBadRequest(text="Noto'g'ri so'rov.") from None
        conversation = self.conversation(tg_user.id)
        if conversation.lock.locked():
            raise web.HTTPTooManyRequests(text="Oldingi amal tugashini kuting.")
        async with conversation.lock:
            await self.check_role_change(conversation, tg_user, admin)
            conversation.cards = []
            conversation.alerts = []
            conversation.admin = admin
            message = Message(
                message_id=secrets.randbelow(2**30) + 1,
                date=datetime.now(UTC),
                chat=Chat(id=tg_user.id, type="private"),
                from_user=tg_user,
            )
            if data.get("callback"):
                try:
                    issued, admin_only = conversation.messages[int(data.get("message_id", 0))]
                except (KeyError, ValueError, TypeError):
                    raise web.HTTPBadRequest(text="Tugma eskirgan. Bo'limni qayta oching.") from None
                if admin_only and not admin:
                    raise web.HTTPForbidden(text="Admin huquqi kerak.")
                allowed = {
                    b.callback_data
                    for row in (issued.reply_markup.inline_keyboard if issued.reply_markup else [])
                    for b in row
                    if b.callback_data
                }
                if data["callback"] not in allowed:
                    raise web.HTTPForbidden(text="Bu tugma sizga tegishli emas.")
                query = CallbackQuery(
                    id="miniapp-" + secrets.token_hex(8),
                    from_user=tg_user,
                    chat_instance="miniapp",
                    message=issued,
                    data=data["callback"],
                )
                update = Update(update_id=secrets.randbelow(2**30), callback_query=query)
            else:
                text = data.get("text", "")
                if not isinstance(text, str) or not text.strip() or len(text) > 4096:
                    raise web.HTTPBadRequest(text="1–4096 belgili matn kiriting.")
                message = message.model_copy(update={"text": text.strip()})
                update = Update(update_id=secrets.randbelow(2**30), message=message)
            token = current.set(conversation)
            try:
                await self.dispatcher.feed_update(self.bot, update)
            finally:
                current.reset(token)
            return web.json_response({"cards": conversation.cards, "alerts": conversation.alerts})

    async def upload(self, request):
        tg_user, user, admin = await self.authenticate(request)
        conversation = self.conversation(tg_user.id)
        if conversation.lock.locked():
            raise web.HTTPTooManyRequests(text="Oldingi amal tugashini kuting.")
        async with conversation.lock:
            await self.check_role_change(conversation, tg_user, admin)
            if not request.content_type.startswith("multipart/"):
                raise web.HTTPBadRequest(text="Rasmni multipart formatda yuboring.")
            reader = await request.multipart()
            part = await reader.next()
            if not part or part.name != "photo":
                raise web.HTTPBadRequest(text="Rasm tanlang.")
            content = bytearray()
            while chunk := await part.read_chunk():
                content.extend(chunk)
                if len(content) > MAX_UPLOAD:
                    raise web.HTTPRequestEntityTooLarge(max_size=MAX_UPLOAD, actual_size=len(content))
            # Decode untrusted bytes rather than trusting extension/MIME type.
            from io import BytesIO

            from PIL import Image, UnidentifiedImageError

            try:
                image = Image.open(BytesIO(content))
                if image.format not in {"PNG", "JPEG", "WEBP"} or image.width * image.height > 20_000_000:
                    raise ValueError
                image.verify()
            except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
                raise web.HTTPBadRequest(text="8 MB gacha JPG, PNG yoki WEBP rasm yuboring.") from None
            # Telegram gives a real file_id only for an uploaded photo. Send it with
            # notifications off and delete it at once, so the user's chat stays empty.
            token = bypass.set(True)
            try:
                sent = await self.bot.send_photo(
                    tg_user.id, BufferedInputFile(bytes(content), filename="receipt.jpg"), disable_notification=True
                )
                with contextlib.suppress(Exception):
                    await self.bot.delete_message(tg_user.id, sent.message_id)
            finally:
                bypass.reset(token)
            incoming = sent.model_copy(update={"from_user": tg_user})
            conversation.cards = []
            conversation.alerts = []
            conversation.admin = admin
            token = current.set(conversation)
            try:
                await self.dispatcher.feed_update(
                    self.bot, Update(update_id=secrets.randbelow(2**30), message=incoming)
                )
            finally:
                current.reset(token)
            return web.json_response({"cards": conversation.cards, "alerts": conversation.alerts})


async def redirect_to_app(request):
    raise web.HTTPFound("/miniapp/")


async def index(request):
    return web.FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


def install(app: web.Application, bot: Bot | None = None, dispatcher: Dispatcher | None = None):
    adapter = MiniApp(bot, dispatcher)
    app.middlewares.append(errors)
    app.router.add_get("/miniapp", redirect_to_app)
    app.router.add_get("/miniapp/", index)
    app.router.add_get("/miniapp/status", adapter.status)
    app.router.add_get("/miniapp/api/bootstrap", adapter.bootstrap)
    app.router.add_post("/miniapp/api/action", adapter.action)
    app.router.add_post("/miniapp/api/upload", adapter.upload)
    app.router.add_post("/miniapp/api/inbox", adapter.inbox)
    app.router.add_get("/miniapp/api/inbox", adapter.inbox)
    app.router.add_get("/miniapp/api/media", adapter.media)
    app.router.add_static("/miniapp/assets/", STATIC, show_index=False)
