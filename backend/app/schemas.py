import uuid
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)

class ProfileOut(ORMModel):
    id: uuid.UUID
    full_name: str | None
    roll_number: str | None
    role: str
    account_status: str
    created_at: datetime
    email: str | None = None
    user_type: str = "institutional"
    expires_at: datetime | None = None

class ProfileUpdate(BaseModel):
    full_name: str | None = None
    roll_number: str | None = None

class ZoneCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_meters: int = Field(gt=0, le=10000)
    is_active: bool = True

class ZoneUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    radius_meters: int | None = Field(default=None, gt=0, le=10000)
    is_active: bool | None = None

class ZoneOut(ORMModel):
    id: uuid.UUID
    name: str
    latitude: float
    longitude: float
    radius_meters: int
    is_active: bool

class BicycleCreate(BaseModel):
    # The backend assigns a permanent ID when the admin leaves this blank.
    qr_code_id: str | None = Field(default=None, min_length=1, max_length=200)
    display_name: str = Field(min_length=1, max_length=160)
    status: Literal["available", "reserved", "in_use", "maintenance", "offline"] = "available"
    current_zone_id: uuid.UUID | None = None

class BicycleUpdate(BaseModel):
    display_name: str | None = None
    status: Literal["available", "reserved", "in_use", "maintenance", "offline"] | None = None
    current_zone_id: uuid.UUID | None = None

class BicycleOut(ORMModel):
    id: uuid.UUID
    qr_code_id: str
    display_name: str
    status: str
    current_zone_id: uuid.UUID | None
    last_latitude: float | None
    last_longitude: float | None
    last_location_at: datetime | None
    created_at: datetime

class RideStart(BaseModel):
    bicycle_id: uuid.UUID
    start_latitude: float | None = Field(default=None, ge=-90, le=90)
    start_longitude: float | None = Field(default=None, ge=-180, le=180)
    start_zone_id: uuid.UUID | None = None

class RideEnd(BaseModel):
    end_latitude: float | None = Field(default=None, ge=-90, le=90)
    end_longitude: float | None = Field(default=None, ge=-180, le=180)
    end_zone_id: uuid.UUID | None = None

class RideOut(ORMModel):
    id: uuid.UUID
    user_id: uuid.UUID
    bicycle_id: uuid.UUID
    status: str
    start_time: datetime
    end_time: datetime | None
    start_latitude: float | None
    start_longitude: float | None
    end_latitude: float | None
    end_longitude: float | None
    start_zone_id: uuid.UUID | None
    end_zone_id: uuid.UUID | None

class ReportCreate(BaseModel):
    bicycle_id: uuid.UUID
    ride_id: uuid.UUID | None = None
    category: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=4000)

class ReportStatusUpdate(BaseModel):
    status: Literal["open", "investigating", "resolved", "rejected"]

class ReportOut(ORMModel):
    id: uuid.UUID
    bicycle_id: uuid.UUID
    reporter_id: uuid.UUID
    ride_id: uuid.UUID | None
    category: str
    description: str
    status: str
    created_at: datetime

class MaintenanceCreate(BaseModel):
    bicycle_id: uuid.UUID
    report_id: uuid.UUID | None = None
    assigned_to: uuid.UUID | None = None
    description: str = Field(min_length=1, max_length=4000)

class MaintenanceUpdate(BaseModel):
    status: Literal["open", "in_progress", "completed", "cancelled"]
    assigned_to: uuid.UUID | None = None

class MaintenanceOut(ORMModel):
    id: uuid.UUID
    bicycle_id: uuid.UUID
    report_id: uuid.UUID | None
    assigned_to: uuid.UUID | None
    description: str
    status: str
    started_at: datetime | None
    completed_at: datetime | None

class HardwareDeviceCreate(BaseModel):
    bicycle_id: uuid.UUID
    device_identifier: str
    device_type: str
    connectivity_status: str = "offline"
    lock_state: str = "locked"
    battery_level: int | None = Field(default=None, ge=0, le=100)
    device_metadata: dict = Field(default_factory=dict)

class HardwareCommandCreate(BaseModel):
    device_id: uuid.UUID
    ride_id: uuid.UUID | None = None
    command_type: Literal["unlock", "lock", "status_check"]
    idempotency_key: str = Field(min_length=1, max_length=200)

class HardwareCommandOut(ORMModel):
    id: uuid.UUID
    device_id: uuid.UUID
    ride_id: uuid.UUID | None
    command_type: str
    status: str
    idempotency_key: str
    requested_at: datetime
    completed_at: datetime | None
    error_message: str | None

# ---------- Guest access ----------
class GuestInvitationCreate(BaseModel):
    email: str | None = Field(default=None, max_length=254)  # leave empty for a code anyone can use
    duration_days: int = Field(ge=1, le=365)                 # how long the guest keeps access after redeeming
    max_uses: int = Field(default=1, ge=1, le=500)
    valid_for_days: int = Field(default=7, ge=1, le=90)      # how long the code itself can be redeemed
    note: str | None = Field(default=None, max_length=200)

class GuestInvitationOut(ORMModel):
    id: uuid.UUID
    code_hint: str
    email: str | None
    duration_days: int
    max_uses: int
    used_count: int
    expires_at: datetime
    is_active: bool
    note: str | None
    created_at: datetime
    status: Literal["active", "used_up", "expired", "revoked"]

class GuestInvitationCreated(GuestInvitationOut):
    code: str  # the plain code. Returned ONCE, only when the invitation is created.
    email_sent: bool = False        # True when the code was emailed to the guest
    email_error: str | None = None  # why it was not emailed (only set when an email address was given)

class GuestCheck(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    code: str = Field(min_length=1, max_length=64)

class GuestCheckOut(BaseModel):
    valid: bool
    duration_days: int | None = None

class GuestRedeem(BaseModel):
    code: str = Field(min_length=1, max_length=64)

class GuestOut(ORMModel):
    id: uuid.UUID
    full_name: str | None
    email: str | None
    account_status: str
    created_at: datetime
    expires_at: datetime | None
    status: Literal["active", "expired"]

class GuestExtend(BaseModel):
    days: int = Field(ge=1, le=365)
