import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, TenantOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class DirectoryEmployee(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    """One employee as last reported by the HR system, keyed by HR employee ID."""

    __tablename__ = "directory_employees"
    __table_args__ = (
        UniqueConstraint("tenant_id", "employee_id", name="uq_directory_employees_tenant_employee"),
        Index("ix_directory_employees_tenant_email", "tenant_id", "email"),
        Index("ix_directory_employees_tenant_status", "tenant_id", "status"),
        Index("ix_directory_employees_tenant_review", "tenant_id", "access_review"),
        Index("ix_directory_employees_tenant_source", "tenant_id", "source_id", "status"),
    )

    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    first_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    middle_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    last_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    location: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    department: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    sub_department: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    manager_employee_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hod_employee_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Names printed next to the RM/HoD IDs in this row: a fallback display name for people
    # whose own row carries no name (for example a subsidiary file with only ID and email).
    manager_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    hod_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    # The source (HR file) that delivers this row. Missing/left is judged within it only.
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("directory_sources.id", ondelete="RESTRICT"), nullable=False
    )
    # An administrator's department edit. The HR value in ``department`` is never overwritten;
    # a later HR file that brings a different department clears the edit (HR wins).
    department_override: Mapped[str | None] = mapped_column(String(200), nullable=True)
    department_override_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    department_override_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # SHA-256 of the normalised HR fields; unchanged rows are skipped on every run.
    row_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # active: in the latest file. missing: absent from the latest file (grace period).
    # left: absent for consecutive runs, access removed.
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    missing_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Nobody from the HR file is invited until an administrator verifies them.
    # pending: awaiting verification. approved: verified and invited (or already had an
    # account). excluded: an administrator decided not to give this employee access.
    access_review: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    @property
    def effective_department(self) -> str:
        return self.department_override or self.department


class DirectoryRun(UUIDPrimaryKeyMixin, TenantOwnedMixin, Base):
    """One processed HR file: the ledger that makes ingestion idempotent and auditable."""

    __tablename__ = "directory_runs"
    __table_args__ = (
        Index("ix_directory_runs_tenant_created", "tenant_id", "created_at"),
        Index("ix_directory_runs_tenant_sha", "tenant_id", "file_sha256"),
        Index("ix_directory_runs_tenant_source", "tenant_id", "source_id", "created_at"),
    )

    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("directory_sources.id", ondelete="CASCADE"), nullable=False
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="inbox")
    # previewed | applied | rejected | duplicate | failed
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    summary: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)
    report: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class DirectorySource(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    """One HR feed (the parent company, or a subsidiary) and how to read it.

    Each source owns the employee rows it delivers: an employee is missing or has left only
    when absent from their own source's files. Exactly one source per workspace is primary;
    it wins when two sources report the same email.

    SFTP: the password or private key is encrypted at rest and never returned to the browser.
    ``trusted_host_key`` is the server's public key an Owner confirmed; every connection
    verifies it before sending credentials. ``presented_host_key`` is the key seen by the
    last "check server", awaiting that confirmation.

    ``column_mapping`` maps canonical fields to the file's headers. Empty means "recognise
    the usual headers"; the first applied file then pins the mapping it used.
    ``header_fingerprint`` is the hash of the headers the mapping was saved against: a file
    whose headers differ is rejected rather than guessed.
    """

    __tablename__ = "directory_sources"
    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_directory_sources_tenant_slug"),
        Index(
            "uq_directory_sources_tenant_primary",
            "tenant_id",
            unique=True,
            postgresql_where=text("is_primary"),
        ),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(60), nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    column_mapping: Mapped[dict[str, str] | None] = mapped_column(JSONB, nullable=True)
    header_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    allowed_email_domains: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    max_drop_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    # Only files whose name fits this pattern (``*`` and ``?``) belong to the source. Empty
    # accepts any name. Keeps one source from picking up another's file in a shared folder.
    file_name_pattern: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    # ``pattern`` (wildcards) or ``exact`` (the file name itself, taken literally).
    file_name_match: Mapped[str] = mapped_column(String(8), nullable=False, default="pattern")

    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    host: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    port: Mapped[int] = mapped_column(Integer, nullable=False, default=22)
    username: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    auth_method: Mapped[str] = mapped_column(String(16), nullable=False, default="password")
    encrypted_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    remote_path: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    trusted_host_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    presented_host_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class DirectorySourceDepartment(UUIDPrimaryKeyMixin, TenantOwnedMixin, Base):
    """A department an administrator added for a source whose HR file has none."""

    __tablename__ = "directory_source_departments"
    __table_args__ = (
        Index(
            "uq_directory_source_departments_name",
            "source_id",
            text("lower(name)"),
            unique=True,
        ),
    )

    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("directory_sources.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
