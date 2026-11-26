"""API hộp thư thông báo của tài khoản đang đăng nhập."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.alert import Alert
from app.models.enums import AlertStatus
from app.models.farm import Farm
from app.models.notification import Notification
from app.schemas.notification import NotificationResponse
from app.schemas.user import UserResponse
from app.services.in_app_notification_service import add_notification

notification_router = APIRouter(prefix="/notifications")


@notification_router.get("", response_model=list[NotificationResponse])
async def list_notifications(
    unread_only: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current: UserResponse = Depends(get_current_user),
):
    """Đưa cảnh báo dịch chưa đọc cũ vào hộp thư để popup bao phủ cả cảnh báo hiện hữu."""
    sent_alerts = list((await db.execute(
        select(Alert, Farm)
        .join(Farm, Farm.id == Alert.farm_id)
        .where(Farm.owner_user_id == current.id, Alert.status == AlertStatus.SENT)
    )).all())
    alert_ids = [alert.id for alert, _ in sent_alerts]
    known_ids = set()
    if alert_ids:
        known_ids = set((await db.execute(
            select(Notification.related_id).where(
                Notification.user_id == current.id,
                Notification.related_type == "alert",
                Notification.related_id.in_(alert_ids),
            )
        )).scalars())
    created = False
    for alert, farm in sent_alerts:
        if alert.id not in known_ids:
            is_radius_alert = bool(alert.risk_basis and alert.risk_basis.startswith("Theo khoảng cách ("))
            category = "disease_alert" if is_radius_alert else "alert_notice"
            title = "CẢNH BÁO DỊCH BỆNH TRONG BÁN KÍNH" if is_radius_alert else "Thông báo cảnh báo dịch bệnh"
            body = f"{alert.message} Đây là cảnh báo được tạo trong phạm vi bán kính của ổ dịch." if is_radius_alert else alert.message
            add_notification(db, current.id, title, body, category, "alert", alert.id)
            created = True
    if created:
        await db.commit()

    stmt = select(Notification).where(Notification.user_id == current.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    stmt = stmt.order_by(Notification.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    return list((await db.execute(stmt)).scalars())


@notification_router.patch("/{notification_id}/read", response_model=NotificationResponse)
async def mark_notification_read(
    notification_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current: UserResponse = Depends(get_current_user),
):
    item = await db.scalar(select(Notification).where(
        Notification.id == notification_id,
        Notification.user_id == current.id,
    ).with_for_update())
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy thông báo")
    item.is_read = True
    await db.commit()
    await db.refresh(item)
    return item


__all__ = ["notification_router"]
