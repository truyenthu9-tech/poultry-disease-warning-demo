"""Tạo thông báo nội bộ trong cùng transaction với nghiệp vụ."""
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import UserRole
from app.models.notification import Notification
from app.models.user import User


def add_notification(
    db: AsyncSession,
    user_id: uuid.UUID,
    title: str,
    body: str,
    category: str,
    related_type: str | None = None,
    related_id: uuid.UUID | None = None,
) -> Notification:
    item = Notification(
        user_id=user_id,
        title=title,
        body=body,
        category=category,
        related_type=related_type,
        related_id=related_id,
    )
    db.add(item)
    return item


async def notify_staff(
    db: AsyncSession,
    title: str,
    body: str,
    category: str,
    related_type: str,
    related_id: uuid.UUID,
) -> None:
    users = (await db.execute(
        select(User.id).where(
            User.is_active.is_(True),
            User.role.in_([UserRole.ADMIN, UserRole.VET_OFFICER]),
        )
    )).scalars()
    for user_id in users:
        add_notification(db, user_id, title, body, category, related_type, related_id)


__all__ = ["add_notification", "notify_staff"]
