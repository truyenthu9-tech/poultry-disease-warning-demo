"""Thông báo in-app response."""
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    body: str
    category: str
    related_type: str | None
    related_id: uuid.UUID | None
    is_read: bool
    created_at: datetime
    updated_at: datetime


__all__ = ["NotificationResponse"]
