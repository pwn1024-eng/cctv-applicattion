"""Recording tables. All three are new: no existing table or column is touched."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, new_id, utcnow


class StorageProfile(Base):
    """Where finished recordings go: a local folder or a cloud bucket. Keys / secrets live in `credentials`."""
    __tablename__ = "storage_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    kind: Mapped[str] = mapped_column(String(16))             # local | s3 | azure | gcs
    config: Mapped[dict] = mapped_column(JSON, default=dict)  # no secrets here
    credential_id: Mapped[str | None] = mapped_column(ForeignKey("credentials.id"))
    last_error: Mapped[str | None] = mapped_column(String(255))
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RecordingGroup(Base):
    """Recording settings of one device group.

    Device groups themselves live in the owner's saved dashboard layout (they have no table of their own),
    so the group is referenced by its id and the owner. Its cameras are read from that layout on every pass,
    which keeps the recorder in step with edits made in the Device Groups page.
    """
    __tablename__ = "recording_groups"
    __table_args__ = (UniqueConstraint("owner_id", "group_id", name="uq_recording_group_owner"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    group_id: Mapped[str] = mapped_column(String(64))
    storage_profile_id: Mapped[str] = mapped_column(ForeignKey("storage_profiles.id"), index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    stream_label: Mapped[str] = mapped_column(String(8), default="main")   # main | sub
    retention_days: Mapped[int] = mapped_column(Integer, default=30)       # 0 = keep until deleted by hand
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Added later (nullable: rows saved before keep today's behaviour; NULL = the default shown in brackets)
    backup_storage_profile_id: Mapped[str | None] = mapped_column(String(36))   # a second copy of every segment (none)
    segment_minutes: Mapped[int | None] = mapped_column(Integer)                # length of one file (server setting)
    record_format: Mapped[str | None] = mapped_column(String(8))                # mp4 | ts (mp4)
    timelapse_speed: Mapped[int | None] = mapped_column(Integer)                # 1 | 2 | 4 | 8, sped up on storing (1)


class RecordingSegment(Base):
    """One finished piece of recording that is already in its storage."""
    __tablename__ = "recording_segments"
    __table_args__ = (
        UniqueConstraint("profile_id", "object_key", name="uq_recording_segment_key"),
        Index("ix_recording_segments_camera_start", "camera_id", "start_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    camera_id: Mapped[str] = mapped_column(String(36))   # not a foreign key: recordings outlive a deleted camera
    site_id: Mapped[str] = mapped_column(String(36), index=True)
    profile_id: Mapped[str] = mapped_column(ForeignKey("storage_profiles.id"), index=True)
    object_key: Mapped[str] = mapped_column(Text)        # path inside the storage profile
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)   # None = keep
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Added later (nullable: segments stored before have none): what recorded it and how
    group_id: Mapped[str | None] = mapped_column(String(64))       # device group id
    group_name: Mapped[str | None] = mapped_column(String(120))
    stream_label: Mapped[str | None] = mapped_column(String(8))    # main | sub
    record_format: Mapped[str | None] = mapped_column(String(8))   # mp4 | ts
    timelapse_speed: Mapped[int | None] = mapped_column(Integer)   # 1 = real time
