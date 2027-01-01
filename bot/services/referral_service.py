import secrets
from datetime import UTC

from sqlalchemy import func, select

from bot.database.session import get_session
from bot.models.referral_stat import ReferralStat
from bot.models.user import User

# Shartli belgilarsiz alifbo: 0/O va 1/I chalkashmaydi.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 5


def _new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


async def ensure_referral_code(telegram_id: int) -> str:
    """Foydalanuvchiga 5 belgili shaxsiy referal kod ajratadi (eski ref_ kodni almashtiradi)."""
    async with get_session() as session:
        result = await session.execute(select(User).where(User.telegram_id == telegram_id))
        user = result.scalar_one_or_none()
        if user is None:
            raise ValueError(f"User {telegram_id} not found")
        code = user.referral_code
        if code and len(code) == CODE_LENGTH and code.isalnum() and not code.startswith("ref_"):
            return code
        for _ in range(20):
            candidate = _new_code()
            exists = await session.execute(select(User.id).where(User.referral_code == candidate))
            if exists.scalar_one_or_none() is None:
                user.referral_code = candidate
                return candidate
        raise RuntimeError("Referal kod yaratib bo'lmadi")


async def get_referral_link(bot_username: str, telegram_id: int) -> str:
    code = await ensure_referral_code(telegram_id)
    return f"https://t.me/{bot_username}?start={code}"


async def get_referrer_by_code(code: str) -> User | None:
    """Referral kod bo'yicha referrer (chaqiruvchi) foydalanuvchini topadi."""
    code = code.strip()
    if not code.startswith("ref_"):
        code = code.upper()
    async with get_session() as session:
        result = await session.execute(select(User).where(User.referral_code == code))
        return result.scalar_one_or_none()


async def add_referral_bonus(
    referrer_id: str,
    referred_id: str,
    bonus_type: str,
    bonus_value: int | None = None,
) -> ReferralStat:
    async with get_session() as session:
        stat = ReferralStat(
            referrer_id=referrer_id,
            referred_id=referred_id,
            bonus_type=bonus_type,
            bonus_value=bonus_value,
        )
        session.add(stat)
        await session.flush()
        return stat


async def get_referral_count(user_id: str) -> int:
    async with get_session() as session:
        result = await session.execute(select(func.count(ReferralStat.id)).where(ReferralStat.referrer_id == user_id))
        return result.scalar() or 0


async def get_referral_active_signal_count(telegram_id: int) -> int:
    """Count how many referred users have an active signal subscription."""
    from datetime import datetime

    from bot.models.subscription import Subscription
    from bot.models.tariff import SignalTariff

    async with get_session() as session:
        # Find all users referred by this telegram_id
        result = await session.execute(select(User).where(User.referred_by == f"ref_{telegram_id}"))
        referred_users = result.scalars().all()
        if not referred_users:
            return 0

        referred_user_ids = [u.id for u in referred_users]
        # Count referred users with at least one active signal subscription
        active_count = await session.execute(
            select(func.count(func.distinct(Subscription.user_id)))
            .join(SignalTariff, Subscription.tariff_id == SignalTariff.id)
            .where(
                Subscription.user_id.in_(referred_user_ids),
                SignalTariff.product_type == "signal",
                Subscription.status == "active",
                Subscription.end_date > datetime.now(UTC),
            )
        )
        return active_count.scalar() or 0
