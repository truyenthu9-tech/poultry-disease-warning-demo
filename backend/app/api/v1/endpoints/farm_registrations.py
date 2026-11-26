"""Đăng ký trang trại kèm báo cáo dịch và chờ cán bộ thú y xét duyệt."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_staff
from app.core.database import get_db
from app.models.enums import FarmRegistrationStatus
from app.models.farm import Farm
from app.models.farm_registration import FarmRegistration
from app.models.user import User
from app.schemas.farm_registration import (
    FarmChangeCreate,
    FarmRegistrationCreate,
    FarmRegistrationReject,
    FarmRegistrationResponse,
)
from app.schemas.user import UserResponse
from app.services.administrative_boundaries import validate_location
from app.utils.geo import geometry_to_location, location_to_geometry
from app.services.in_app_notification_service import add_notification, notify_staff

farm_registration_router = APIRouter(prefix="/farm-registrations")


async def _get_for_review(db: AsyncSession, registration_id: uuid.UUID) -> FarmRegistration:
    registration = await db.scalar(
        select(FarmRegistration)
        .where(FarmRegistration.id == registration_id)
        .with_for_update()
    )
    if registration is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy hồ sơ đăng ký")
    if registration.status != FarmRegistrationStatus.PENDING.value:
        raise HTTPException(status.HTTP_409_CONFLICT, "Hồ sơ này đã được xử lý")
    return registration


@farm_registration_router.post(
    "", response_model=FarmRegistrationResponse, status_code=status.HTTP_201_CREATED
)
async def submit_farm_registration(
    payload: FarmRegistrationCreate,
    db: AsyncSession = Depends(get_db),
    current: UserResponse = Depends(get_current_user),
):
    """Lưu hồ sơ đăng ký riêng tư; chưa tạo trang trại đến khi cán bộ chấp thuận."""
    await validate_location(payload.province, payload.commune, payload.location.model_dump())
    data = payload.model_dump(exclude={"location", "email"})
    registration = FarmRegistration(
        **data,
        email=str(payload.email) if payload.email else current.email,
        submitted_by_id=current.id,
        location=location_to_geometry(payload.location.latitude, payload.location.longitude),
        status=FarmRegistrationStatus.PENDING.value,
        operation="create",
    )
    db.add(registration)
    await db.flush()
    await notify_staff(
        db, "Yêu cầu đăng ký trang trại mới", f"{registration.farm_name} đang chờ duyệt.",
        "farm_request", "farm_registration", registration.id,
    )
    await db.commit()
    await db.refresh(registration)
    return registration


@farm_registration_router.post("/change/{farm_id}", response_model=FarmRegistrationResponse, status_code=status.HTTP_201_CREATED)
async def submit_farm_change(
    farm_id: uuid.UUID,
    payload: FarmChangeCreate,
    db: AsyncSession = Depends(get_db),
    current: UserResponse = Depends(get_current_user),
):
    farm = await db.scalar(
        select(Farm).where(Farm.id == farm_id, Farm.owner_user_id == current.id).with_for_update()
    )
    if farm is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy trang trại thuộc tài khoản của bạn")
    pending = await db.scalar(
        select(FarmRegistration.id).where(
            FarmRegistration.farm_id == farm.id,
            FarmRegistration.status == FarmRegistrationStatus.PENDING.value,
        )
    )
    if pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "Trang trại này đã có yêu cầu đang chờ duyệt")

    data = payload.data
    if data is not None:
        await validate_location(data.province, data.commune, data.location.model_dump())
    request = FarmRegistration(
        submitted_by_id=current.id,
        status=FarmRegistrationStatus.PENDING.value,
        operation=payload.operation,
        farm_id=farm.id,
        farm_name=data.farm_name if data else farm.name,
        owner_name=data.owner_name if data else farm.owner_name,
        phone=data.phone if data else farm.phone,
        email=str(data.email) if data and data.email else (farm.email if data is None else None),
        address=data.address if data else farm.address,
        province=data.province if data else farm.province,
        district=data.district if data else farm.district,
        commune=data.commune if data else farm.commune,
        hamlet=data.hamlet if data else farm.hamlet,
        poultry_type=data.poultry_type if data else farm.poultry_type,
        capacity=data.capacity if data else farm.capacity,
        location=location_to_geometry(data.location.latitude, data.location.longitude) if data else farm.location,
    )
    db.add(request)
    await db.flush()
    await notify_staff(
        db, "Yêu cầu thay đổi trang trại", f"Yêu cầu {payload.operation} trang trại {farm.name} đang chờ duyệt.",
        "farm_request", "farm_registration", request.id,
    )
    await db.commit()
    await db.refresh(request)
    return request


@farm_registration_router.get("/mine", response_model=list[FarmRegistrationResponse])
async def list_my_farm_registrations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current: UserResponse = Depends(get_current_user),
):
    stmt = (
        select(FarmRegistration)
        .where(FarmRegistration.submitted_by_id == current.id)
        .order_by(FarmRegistration.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list((await db.execute(stmt)).scalars())


@farm_registration_router.get(
    "", response_model=list[FarmRegistrationResponse], dependencies=[Depends(require_staff)]
)
async def list_farm_registrations(
    status_: FarmRegistrationStatus | None = Query(default=FarmRegistrationStatus.PENDING, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(FarmRegistration)
    if status_ is not None:
        stmt = stmt.where(FarmRegistration.status == status_.value)
    stmt = stmt.order_by(FarmRegistration.created_at.asc()).offset((page - 1) * page_size).limit(page_size)
    return list((await db.execute(stmt)).scalars())


@farm_registration_router.post(
    "/{registration_id}/approve", response_model=FarmRegistrationResponse
)
async def approve_farm_registration(
    registration_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current: UserResponse = Depends(require_staff),
):
    """Chấp thuận hồ sơ và tạo trang trại trong một giao dịch."""
    registration = await _get_for_review(db, registration_id)
    now = datetime.now(timezone.utc)
    if registration.operation != "delete":
        await validate_location(
            registration.province, registration.commune, geometry_to_location(registration.location),
        )

    if registration.operation == "delete":
        farm = await db.get(Farm, registration.farm_id, with_for_update=True)
        if farm is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Trang trại cần xóa không còn tồn tại")
        await db.delete(farm)
        registration.farm_id = None
    elif registration.operation == "update":
        farm = await db.get(Farm, registration.farm_id, with_for_update=True)
        if farm is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Trang trại cần cập nhật không còn tồn tại")
        farm.name = registration.farm_name
        farm.owner_name = registration.owner_name
        farm.phone = registration.phone
        farm.email = registration.email
        farm.address = registration.address
        farm.province = registration.province
        farm.district = registration.district
        farm.commune = registration.commune
        farm.hamlet = registration.hamlet
        farm.poultry_type = registration.poultry_type
        farm.capacity = registration.capacity
        farm.location = registration.location
    else:
        farm = Farm(
        name=registration.farm_name,
        owner_name=registration.owner_name,
        phone=registration.phone,
        email=registration.email,
        address=registration.address,
        province=registration.province,
        district=registration.district,
        commune=registration.commune,
        hamlet=registration.hamlet,
        poultry_type=registration.poultry_type,
        capacity=registration.capacity,
        is_active=True,
        owner_user_id=registration.submitted_by_id,
        location=registration.location,
        )
        db.add(farm)
        await db.flush()

    registration.status = FarmRegistrationStatus.APPROVED.value
    registration.reviewed_by_id = current.id
    registration.reviewed_at = now
    if registration.operation == "create":
        registration.farm_id = farm.id
    operation_text = {"create": "đã được tạo", "update": "đã được cập nhật", "delete": "đã được xóa"}.get(registration.operation, "đã được xử lý")
    add_notification(
        db, registration.submitted_by_id,
        "Yêu cầu trang trại đã được duyệt",
        f"Yêu cầu {registration.operation} trang trại {registration.farm_name} {operation_text}.",
        "farm_request_result", "farm_registration", registration.id,
    )
    await db.commit()
    await db.refresh(registration)
    return registration


@farm_registration_router.post(
    "/{registration_id}/reject", response_model=FarmRegistrationResponse
)
async def reject_farm_registration(
    registration_id: uuid.UUID,
    payload: FarmRegistrationReject,
    db: AsyncSession = Depends(get_db),
    current: UserResponse = Depends(require_staff),
):
    """Từ chối hồ sơ và lưu lý do để người gửi xem được."""
    registration = await _get_for_review(db, registration_id)
    registration.status = FarmRegistrationStatus.REJECTED.value
    registration.reviewed_by_id = current.id
    registration.reviewed_at = datetime.now(timezone.utc)
    registration.review_note = payload.review_note
    add_notification(
        db, registration.submitted_by_id,
        "Yêu cầu trang trại cần bổ sung",
        f"Yêu cầu {registration.operation} trang trại {registration.farm_name} cần bổ sung: {payload.review_note}",
        "farm_request_result", "farm_registration", registration.id,
    )
    await db.commit()
    await db.refresh(registration)
    return registration


__all__ = ["farm_registration_router"]
