"""AquaSmart relational schema (PostgreSQL in production, SQLite for local dev).

Ownership chain used for data isolation:  User(farmer) -> Farm -> Tank -> {Device, Aerator, Camera, readings, ...}
"""
from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (JSON, BigInteger, Boolean, Date, DateTime, Enum, Float, ForeignKey, Index, Integer, String,
                        Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from sqlalchemy.types import TypeDecorator


class UTCDateTime(TypeDecorator):
    """Stores UTC; always returns timezone-aware datetimes (SQLite drops tzinfo otherwise)."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc) if value is not None else None

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


def now() -> datetime:
    return datetime.now(timezone.utc)


def uid() -> str:
    return str(uuid.uuid4())


def E(enum_cls, name):
    return Enum(enum_cls, name=name, values_callable=lambda e: [m.value for m in e], native_enum=False, length=40)


class Role(str, enum.Enum):
    FARMER = "farmer"
    TECHNICIAN = "technician"
    SUPER_ADMIN = "super_admin"


# --------------------------------------------------------------------------------------------- users
class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    full_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    mobile: Mapped[str] = mapped_column(String(20), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(E(Role, "user_role"), index=True)
    state: Mapped[str] = mapped_column(String(100), default="")
    district: Mapped[str] = mapped_column(String(100), default="")
    village: Mapped[str] = mapped_column(String(100), default="")
    avatar_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    share_location_with_services: Mapped[bool] = mapped_column(Boolean, default=False)
    notify_email: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_sms: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    farms: Mapped[list["Farm"]] = relationship(back_populates="owner")


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    used: Mapped[bool] = mapped_column(Boolean, default=False)


# --------------------------------------------------------------------------------------------- farms & tanks
class Farm(Base):
    __tablename__ = "farms"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(String(500), default="")
    state: Mapped[str] = mapped_column(String(100), default="")
    district: Mapped[str] = mapped_column(String(100), default="")
    village: Mapped[str] = mapped_column(String(100), default="")
    acreage: Mapped[float] = mapped_column(Float, default=0.0)
    num_ponds: Mapped[int] = mapped_column(Integer, default=0)
    species_cultivated: Mapped[str] = mapped_column(String(300), default="")
    photos: Mapped[list] = mapped_column(JSON, default=list)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_captured_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    location_method: Mapped[str | None] = mapped_column(String(20), nullable=True)      # gps | map | manual
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    owner: Mapped[User] = relationship(back_populates="farms")
    tanks: Mapped[list["Tank"]] = relationship(back_populates="farm", cascade="all, delete-orphan")


class SpeciesProfile(Base):
    """Configurable operating profile (thresholds + aerator control). Never assume fish == shrimp."""
    __tablename__ = "species_profiles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    key: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    group: Mapped[str] = mapped_column(String(20))              # Fish | Shrimp
    culture_type: Mapped[str] = mapped_column(String(50))
    thresholds: Mapped[dict] = mapped_column(JSON)              # param -> {"low":[n,w,h], "high":[n,w,h]}
    control: Mapped[dict] = mapped_column(JSON)                 # on, predictive_on, off, critical
    notes: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, onupdate=now)


class Tank(Base):
    __tablename__ = "tanks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(40))
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    species_profile_id: Mapped[str] = mapped_column(ForeignKey("species_profiles.id"))
    species_name: Mapped[str] = mapped_column(String(200))
    length_m: Mapped[float] = mapped_column(Float)
    width_m: Mapped[float] = mapped_column(Float)
    depth_m: Mapped[float] = mapped_column(Float)
    stocking_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    stocking_quantity: Mapped[int] = mapped_column(Integer, default=0)
    current_population: Mapped[int] = mapped_column(Integer, default=0)
    avg_weight_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")          # active | fallow | harvested
    threshold_overrides: Mapped[dict] = mapped_column(JSON, default=dict)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    farm: Mapped[Farm] = relationship(back_populates="tanks")
    profile: Mapped[SpeciesProfile] = relationship()
    __table_args__ = (UniqueConstraint("farm_id", "code", name="uq_tank_code_per_farm"),)


# --------------------------------------------------------------------------------------------- IoT
class Device(Base):
    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    device_uid: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    device_type: Mapped[str] = mapped_column(String(40))          # esp32_controller, esp32_cam, do_sensor, ph_sensor, ...
    manufacturer: Mapped[str] = mapped_column(String(100), default="")
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    tank_id: Mapped[str | None] = mapped_column(ForeignKey("tanks.id", ondelete="SET NULL"), nullable=True, index=True)
    installed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    firmware_version: Mapped[str] = mapped_column(String(40), default="")
    comm_method: Mapped[str] = mapped_column(String(20), default="mqtt")   # mqtt | rest
    api_key_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="never_seen")  # online | offline | never_seen | deactivated
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    battery_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    rssi_dbm: Mapped[float | None] = mapped_column(Float, nullable=True)
    fault: Mapped[str | None] = mapped_column(String(200), nullable=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class DeviceLog(Base):
    __tablename__ = "device_logs"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, index=True)
    level: Mapped[str] = mapped_column(String(10), default="info")
    message: Mapped[str] = mapped_column(String(500))


class SensorReading(Base):
    """Time-series table. On PostgreSQL + TimescaleDB convert with create_hypertable('sensor_readings','ts')."""
    __tablename__ = "sensor_readings"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    tank_id: Mapped[str] = mapped_column(ForeignKey("tanks.id", ondelete="CASCADE"))
    device_id: Mapped[str | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime())
    received_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    dissolved_oxygen: Mapped[float | None] = mapped_column(Float, nullable=True)
    ph: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    turbidity: Mapped[float | None] = mapped_column(Float, nullable=True)
    salinity: Mapped[float | None] = mapped_column(Float, nullable=True)
    ammonia: Mapped[float | None] = mapped_column(Float, nullable=True)
    nitrite: Mapped[float | None] = mapped_column(Float, nullable=True)
    water_level: Mapped[float | None] = mapped_column(Float, nullable=True)
    orp: Mapped[float | None] = mapped_column(Float, nullable=True)
    sensor_status: Mapped[str] = mapped_column(String(20), default="Normal")
    source: Mapped[str] = mapped_column(String(20), default="hardware")    # hardware | simulated | manual
    risk_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    __table_args__ = (Index("ix_readings_tank_ts", "tank_id", "ts"),)


# --------------------------------------------------------------------------------------------- aerators
class Aerator(Base):
    __tablename__ = "aerators"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    tank_id: Mapped[str] = mapped_column(ForeignKey("tanks.id", ondelete="CASCADE"), index=True)
    aerator_type: Mapped[str] = mapped_column(String(60), default="Paddlewheel")
    manufacturer: Mapped[str] = mapped_column(String(100), default="")
    power_w: Mapped[float] = mapped_column(Float, default=746.0)
    voltage: Mapped[float] = mapped_column(Float, default=230.0)
    installed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    controller_device_id: Mapped[str | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    mode: Mapped[str] = mapped_column(String(20), default="auto")          # auto | manual | scheduled
    state: Mapped[str] = mapped_column(String(10), default="off")          # on | off
    trigger: Mapped[str | None] = mapped_column(String(30), nullable=True)
    fault: Mapped[str | None] = mapped_column(String(100), nullable=True)
    connection_status: Mapped[str] = mapped_column(String(20), default="unknown")
    predictive_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    schedule: Mapped[list] = mapped_column(JSON, default=list)             # [{"start":"01:00","end":"05:00"}]
    min_runtime_min: Mapped[int] = mapped_column(Integer, default=60)
    max_runtime_min: Mapped[int] = mapped_column(Integer, default=480)
    min_off_min: Mapped[int] = mapped_column(Integer, default=30)
    session_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_off_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_command: Mapped[str | None] = mapped_column(String(30), nullable=True)
    last_command_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_ack_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_comm_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    total_runtime_min: Mapped[float] = mapped_column(Float, default=0.0)
    energy_wh: Mapped[float] = mapped_column(Float, default=0.0)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class AeratorCommand(Base):
    __tablename__ = "aerator_commands"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    aerator_id: Mapped[str] = mapped_column(ForeignKey("aerators.id", ondelete="CASCADE"), index=True)
    command: Mapped[str] = mapped_column(String(20))                       # on | off
    trigger: Mapped[str] = mapped_column(String(30))
    issued_by: Mapped[str | None] = mapped_column(String(36), nullable=True)   # user id, or NULL for automation
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    status: Mapped[str] = mapped_column(String(20), default="pending")     # pending | acked | failed | timeout
    acked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class AeratorLog(Base):
    __tablename__ = "aerator_logs"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    aerator_id: Mapped[str] = mapped_column(ForeignKey("aerators.id", ondelete="CASCADE"), index=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, index=True)
    event: Mapped[str] = mapped_column(String(30))         # ON | OFF | MODE | FAULT | ACK | RECOVERY
    trigger: Mapped[str | None] = mapped_column(String(30), nullable=True)
    do_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    runtime_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    energy_wh: Mapped[float | None] = mapped_column(Float, nullable=True)
    detail: Mapped[str] = mapped_column(String(500), default="")
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


# --------------------------------------------------------------------------------------------- cameras & screening
class Camera(Base):
    __tablename__ = "cameras"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    camera_type: Mapped[str] = mapped_column(String(30))          # esp32_cam | ip_camera | network_camera | usb_camera
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    tank_id: Mapped[str | None] = mapped_column(ForeignKey("tanks.id", ondelete="SET NULL"), nullable=True)
    location_desc: Mapped[str] = mapped_column(String(200), default="")
    address: Mapped[str] = mapped_column(String(200), default="")          # IP / device identifier (owner/admin only)
    stream_url: Mapped[str] = mapped_column(String(500), default="")       # MJPEG/HLS if reachable from the viewer
    connection_method: Mapped[str] = mapped_column(String(30), default="wifi")
    installed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="never_seen")
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    device_id: Mapped[str | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    # v1.1 additions (added to existing databases by core/migrate.py)
    mounting_depth_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    resolution: Mapped[str] = mapped_column(String(20), default="")
    frame_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    storage_info: Mapped[str] = mapped_column(String(200), default="")
    calibration_status: Mapped[str] = mapped_column(String(24), default="uncalibrated")   # uncalibrated | reference_object
    last_capture_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    maintenance_log: Mapped[list] = mapped_column(JSON, default=list)


class CameraImage(Base):
    __tablename__ = "camera_images"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    camera_id: Mapped[str | None] = mapped_column(ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True, index=True)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    tank_id: Mapped[str | None] = mapped_column(ForeignKey("tanks.id", ondelete="SET NULL"), nullable=True)
    path: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(20))               # camera | upload
    captured_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    uploaded_by: Mapped[str | None] = mapped_column(String(36), nullable=True)


class ScreeningRecord(Base):
    __tablename__ = "screening_records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    group: Mapped[str] = mapped_column(String(10))                # fish | shrimp
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    tank_id: Mapped[str | None] = mapped_column(ForeignKey("tanks.id", ondelete="SET NULL"), nullable=True)
    species: Mapped[str] = mapped_column(String(200), default="")
    image_path: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    created_by: Mapped[str] = mapped_column(String(36))
    model_status: Mapped[str] = mapped_column(String(30))         # no_model_deployed | screened
    model_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    predicted_class: Mapped[str | None] = mapped_column(String(100), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    farmer_notes: Mapped[str] = mapped_column(Text, default="")
    expert_status: Mapped[str] = mapped_column(String(20), default="pending")   # pending | confirmed | rejected
    expert_notes: Mapped[str] = mapped_column(Text, default="")
    expert_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lab_status: Mapped[str] = mapped_column(String(20), default="not_tested")   # not_tested | requested | positive | negative


# --------------------------------------------------------------------------------------------- operations
class FeedingRecord(Base):
    __tablename__ = "feeding_records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tank_id: Mapped[str] = mapped_column(ForeignKey("tanks.id", ondelete="CASCADE"), index=True)
    fed_at: Mapped[datetime] = mapped_column(UTCDateTime())
    feed_type: Mapped[str] = mapped_column(String(100), default="")
    brand: Mapped[str] = mapped_column(String(100), default="")
    quantity_g: Mapped[float] = mapped_column(Float)
    response: Mapped[str] = mapped_column(String(20), default="good")     # good | moderate | poor
    wastage_g: Mapped[float] = mapped_column(Float, default=0.0)
    notes: Mapped[str] = mapped_column(Text, default="")
    recorded_by: Mapped[str] = mapped_column(String(36))


class MortalityRecord(Base):
    __tablename__ = "mortality_records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tank_id: Mapped[str] = mapped_column(ForeignKey("tanks.id", ondelete="CASCADE"), index=True)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime())
    count: Mapped[int] = mapped_column(Integer)
    suspected_cause: Mapped[str] = mapped_column(String(200), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    recorded_by: Mapped[str] = mapped_column(String(36))


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    tank_id: Mapped[str | None] = mapped_column(ForeignKey("tanks.id", ondelete="CASCADE"), nullable=True, index=True)
    category: Mapped[str] = mapped_column(String(40))             # low_do, critical_do, ph, temperature, ammonia, ...
    severity: Mapped[str] = mapped_column(String(10))             # info | warning | high | critical
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(15), default="open")       # open | acknowledged | resolved
    dedupe_key: Mapped[str] = mapped_column(String(200), index=True)
    occurrences: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    acknowledged_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    escalated_to: Mapped[str | None] = mapped_column(String(36), nullable=True)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    alert_id: Mapped[str | None] = mapped_column(ForeignKey("alerts.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str] = mapped_column(String(300), default="")
    severity: Mapped[str] = mapped_column(String(10), default="info")
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    email_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, index=True)


# --------------------------------------------------------------------------------------------- services
class ServiceProvider(Base):
    """Directory entry: feed_shop | technician | laboratory | input_shop | expert.
    Only admin-created or admin-verified records are marked verified=True. Nothing is invented."""
    __tablename__ = "service_providers"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    category: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(200))
    contact_person: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(30), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    address: Mapped[str] = mapped_column(String(500), default="")
    state: Mapped[str] = mapped_column(String(100), default="")
    district: Mapped[str] = mapped_column(String(100), default="")
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    operating_hours: Mapped[str] = mapped_column(String(200), default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verification_note: Mapped[str] = mapped_column(String(300), default="")
    listing_source: Mapped[str] = mapped_column(String(30), default="admin_entry")  # admin_entry | provider_submitted | demo_sample
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class Enquiry(Base):
    __tablename__ = "enquiries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    provider_id: Mapped[str] = mapped_column(ForeignKey("service_providers.id", ondelete="CASCADE"), index=True)
    farmer_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    farm_id: Mapped[str | None] = mapped_column(ForeignKey("farms.id", ondelete="SET NULL"), nullable=True)
    kind: Mapped[str] = mapped_column(String(20))                 # enquiry | quotation | delivery
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="sent")
    response: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class ServiceRequest(Base):
    __tablename__ = "service_requests"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    farmer_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    tank_id: Mapped[str | None] = mapped_column(ForeignKey("tanks.id", ondelete="SET NULL"), nullable=True)
    device_id: Mapped[str | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    aerator_id: Mapped[str | None] = mapped_column(ForeignKey("aerators.id", ondelete="SET NULL"), nullable=True)
    category: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(10), default="normal")
    photos: Mapped[list] = mapped_column(JSON, default=list)
    share_location: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="open")   # open|assigned|accepted|in_progress|completed|closed|cancelled
    technician_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    preferred_provider_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    inspection_notes: Mapped[str] = mapped_column(Text, default="")
    repair_notes: Mapped[str] = mapped_column(Text, default="")
    outcome: Mapped[str] = mapped_column(Text, default="")
    service_photos: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, onupdate=now)


class ServiceRequestUpdate(Base):
    __tablename__ = "service_request_updates"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("service_requests.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[str] = mapped_column(String(36))
    actor_role: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(Text, default="")
    ts: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class LabSample(Base):
    __tablename__ = "lab_samples"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    farmer_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    tank_id: Mapped[str | None] = mapped_column(ForeignKey("tanks.id", ondelete="SET NULL"), nullable=True)
    laboratory_id: Mapped[str | None] = mapped_column(ForeignKey("service_providers.id", ondelete="SET NULL"), nullable=True)
    collection_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    test_parameters: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="requested")  # requested|collected|testing|reported
    results: Mapped[dict] = mapped_column(JSON, default=dict)
    report_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")  # unverified|verified|rejected
    verified_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


# --------------------------------------------------------------------------------------------- datasets & ML
class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(40), index=True)
    source_type: Mapped[str] = mapped_column(String(30), index=True)   # synthetic|public_dataset|aquasmart_hardware|expert_verified|unverified
    source: Mapped[str] = mapped_column(String(500), default="")
    license: Mapped[str] = mapped_column(String(300))
    species: Mapped[str] = mapped_column(String(100), default="mixed")
    status: Mapped[str] = mapped_column(String(30), default="uploaded", index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, onupdate=now)
    versions: Mapped[list["DatasetVersion"]] = relationship(back_populates="dataset", order_by="DatasetVersion.version_number",
                                                            cascade="all, delete-orphan")


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    original_filename: Mapped[str] = mapped_column(String(300))
    stored_path: Mapped[str] = mapped_column(String(600))
    file_format: Mapped[str] = mapped_column(String(20))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    column_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    validation_status: Mapped[str] = mapped_column(String(30), default="pending")
    quality_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    labels: Mapped[dict] = mapped_column(JSON, default=dict)
    notes: Mapped[str] = mapped_column(Text, default="")
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    dataset: Mapped[Dataset] = relationship(back_populates="versions")
    __table_args__ = (UniqueConstraint("dataset_id", "version_number", name="uq_dataset_version"),)


class MLModel(Base):
    __tablename__ = "ml_models"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    task: Mapped[str] = mapped_column(String(40), index=True)   # do_forecast | risk_classification | sensor_fault | fish_image | shrimp_image
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    versions: Mapped[list["MLModelVersion"]] = relationship(back_populates="model", order_by="MLModelVersion.version",
                                                            cascade="all, delete-orphan")


class MLModelVersion(Base):
    __tablename__ = "ml_model_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    model_id: Mapped[str] = mapped_column(ForeignKey("ml_models.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    algorithm: Mapped[str] = mapped_column(String(60))
    dataset_version_id: Mapped[str | None] = mapped_column(ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="registered")  # registered|training|trained|failed|approved|deployed|deactivated
    training_info: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    artifact_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    trained_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    deployed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    model: Mapped[MLModel] = relationship(back_populates="versions")
    __table_args__ = (UniqueConstraint("model_id", "version", name="uq_model_version"),)


class Prediction(Base):
    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    tank_id: Mapped[str] = mapped_column(ForeignKey("tanks.id", ondelete="CASCADE"))
    model_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    based_on_reading_ts: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    do_15: Mapped[float | None] = mapped_column(Float, nullable=True)
    do_30: Mapped[float | None] = mapped_column(Float, nullable=True)
    do_60: Mapped[float | None] = mapped_column(Float, nullable=True)
    risk_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    risk_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    anomaly: Mapped[str | None] = mapped_column(String(40), nullable=True)
    contributing: Mapped[list] = mapped_column(JSON, default=list)
    recommendations: Mapped[list] = mapped_column(JSON, default=list)
    data_source: Mapped[str] = mapped_column(String(20), default="hardware")
    __table_args__ = (Index("ix_predictions_tank_created", "tank_id", "created_at"),)


# --------------------------------------------------------------------------------------------- platform
class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    actor_role: Mapped[str | None] = mapped_column(String(30), nullable=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, index=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, onupdate=now)


# ------------------------------------------------------------------------------------- underwater intelligence (v1.1)
class UwVideo(Base):
    """An uploaded underwater video (or image-sequence source) and its processing state."""
    __tablename__ = "uw_videos"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    tank_id: Mapped[str | None] = mapped_column(ForeignKey("tanks.id", ondelete="SET NULL"), nullable=True, index=True)
    camera_id: Mapped[str | None] = mapped_column(ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True)
    species_group: Mapped[str] = mapped_column(String(10), default="fish")            # fish | shrimp
    original_name: Mapped[str] = mapped_column(String(200))
    stored_path: Mapped[str] = mapped_column(String(300))                             # relative to STORAGE_DIR (farm/<id>/uw/...)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    fps: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    codec: Mapped[str | None] = mapped_column(String(30), nullable=True)
    recorded_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="uploaded", index=True)   # uploaded|queued|processing|completed|failed|requires_review
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str] = mapped_column(String(500), default="")
    frame_interval_s: Mapped[float] = mapped_column(Float, default=1.0)
    detector: Mapped[str] = mapped_column(String(40), default="")                     # none | motion_candidates | model
    model_version_id: Mapped[str | None] = mapped_column(ForeignKey("ml_model_versions.id", ondelete="SET NULL"), nullable=True)
    quality: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    notes: Mapped[str] = mapped_column(String(1000), default="")
    uploaded_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class UwFrame(Base):
    __tablename__ = "uw_frames"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    video_id: Mapped[str] = mapped_column(ForeignKey("uw_videos.id", ondelete="CASCADE"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    t_sec: Mapped[float] = mapped_column(Float)
    path: Mapped[str] = mapped_column(String(300))
    annotated_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    motion_score: Mapped[float] = mapped_column(Float, default=0.0)                    # fraction of pixels that moved (0-1)
    sharpness: Mapped[float] = mapped_column(Float, default=0.0)                       # variance of Laplacian
    brightness: Mapped[float] = mapped_column(Float, default=0.0)                      # 0-255 mean
    contrast: Mapped[float] = mapped_column(Float, default=0.0)
    usable: Mapped[bool] = mapped_column(Boolean, default=True)
    reject_reason: Mapped[str] = mapped_column(String(80), default="")
    n_detections: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (Index("ix_uw_frames_video_idx", "video_id", "idx"),)


class UwTrack(Base):
    __tablename__ = "uw_tracks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    video_id: Mapped[str] = mapped_column(ForeignKey("uw_videos.id", ondelete="CASCADE"), index=True)
    track_no: Mapped[int] = mapped_column(Integer)
    first_t: Mapped[float] = mapped_column(Float)
    last_t: Mapped[float] = mapped_column(Float)
    n_obs: Mapped[int] = mapped_column(Integer)
    mean_conf: Mapped[float] = mapped_column(Float)
    mean_speed_px_s: Mapped[float | None] = mapped_column(Float, nullable=True)       # pixel units; NOT cm/s (no calibration)
    direction_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_status: Mapped[str] = mapped_column(String(12), default="auto")            # auto|confirmed|rejected
    reviewed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    manual_length_cm: Mapped[float | None] = mapped_column(Float, nullable=True)      # expert-entered body length
    __table_args__ = (UniqueConstraint("video_id", "track_no", name="uq_uw_track"),)


class UwDetection(Base):
    __tablename__ = "uw_detections"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    video_id: Mapped[str] = mapped_column(ForeignKey("uw_videos.id", ondelete="CASCADE"), index=True)
    frame_id: Mapped[str] = mapped_column(ForeignKey("uw_frames.id", ondelete="CASCADE"), index=True)
    track_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    x1: Mapped[float] = mapped_column(Float)          # normalised 0-1 image coordinates
    y1: Mapped[float] = mapped_column(Float)
    x2: Mapped[float] = mapped_column(Float)
    y2: Mapped[float] = mapped_column(Float)
    conf: Mapped[float] = mapped_column(Float)
    label: Mapped[str] = mapped_column(String(40), default="object")
    source: Mapped[str] = mapped_column(String(24), default="motion_candidate")        # motion_candidate | model | manual
    review_status: Mapped[str] = mapped_column(String(12), default="auto")


class UwCalibration(Base):
    """Reference-object calibration for one video. Valid only for animals at about the reference distance."""
    __tablename__ = "uw_calibrations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    video_id: Mapped[str] = mapped_column(ForeignKey("uw_videos.id", ondelete="CASCADE"), unique=True, index=True)
    camera_id: Mapped[str | None] = mapped_column(ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True)
    reference_length_cm: Mapped[float] = mapped_column(Float)
    reference_pixels: Mapped[float] = mapped_column(Float)
    pixels_per_cm: Mapped[float] = mapped_column(Float)
    reference_note: Mapped[str] = mapped_column(String(300), default="")           # what object, how far from the lens
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class LengthWeightParam(Base):
    """Species-specific W = a * L^b (L in cm, W in g). No defaults are shipped: every row records its source."""
    __tablename__ = "length_weight_params"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    species_key: Mapped[str] = mapped_column(String(60), index=True)
    a: Mapped[float] = mapped_column(Float)
    b: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(300))
    validated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class RovDevice(Base):
    """Registry entry for an ROV. Registration does not mean a robot exists or is connected."""
    __tablename__ = "rov_devices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    design_notes: Mapped[dict] = mapped_column(JSON, default=dict)     # planned components: camera, lights, thrusters, tether, ...
    max_depth_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    tether_length_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="not_connected")   # no telemetry channel exists in this build
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class RovSession(Base):
    """A manually operated inspection session recorded by a person; footage is attached by importing the video."""
    __tablename__ = "rov_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    rov_id: Mapped[str] = mapped_column(ForeignKey("rov_devices.id", ondelete="CASCADE"), index=True)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    tank_id: Mapped[str | None] = mapped_column(ForeignKey("tanks.id", ondelete="SET NULL"), nullable=True)
    operator_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    max_depth_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    video_id: Mapped[str | None] = mapped_column(ForeignKey("uw_videos.id", ondelete="SET NULL"), nullable=True)
    notes: Mapped[str] = mapped_column(String(1000), default="")
