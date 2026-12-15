from functools import lru_cache
from pathlib import Path

from pydantic import EmailStr, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
# One .env at the repository root serves backend and frontend, locally and on the
# server. Inside the container no such file exists; Compose injects the values.
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "TRANSPIRE API"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    # Where the HR file fetcher drops the daily employee report, one sub-folder per
    # workspace shortname (e.g. backend/file/hrms_data/transpire-local/report.xlsx).
    hr_directory_inbox_dir: str = Field(
        default=str(REPO_ROOT / "backend" / "file" / "hrms_data"),
        validation_alias="HR_DIRECTORY_INBOX_DIR",
    )
    # Customers' SFTP servers are reached directly. Loopback, link-local (including cloud
    # metadata), multicast and reserved addresses are always refused, and private ranges
    # unless listed here (comma-separated CIDRs, e.g. "10.20.0.0/16" for a VPN).
    hr_sftp_allowed_networks: str = Field(default="", validation_alias="HR_SFTP_ALLOWED_NETWORKS")
    hr_sftp_timeout_seconds: float = Field(default=20.0, validation_alias="HR_SFTP_TIMEOUT_SECONDS")
    database_url: str = Field(
        default="postgresql+asyncpg://transpire:change-me@localhost:5432/transpire",
        validation_alias="DATABASE_URL",
    )
    cors_origins: str = Field(
        default="http://localhost:3000",
        validation_alias="CORS_ORIGINS",
    )
    cors_origin_regex: str = Field(
        default="",
        validation_alias="CORS_ORIGIN_REGEX",
    )
    allowed_hosts: str = Field(
        default="localhost,127.0.0.1,testserver",
        validation_alias="ALLOWED_HOSTS",
    )
    email_backend: str = Field(default="console", validation_alias="EMAIL_BACKEND")
    email_from_address: EmailStr = Field(
        default="no-reply@transpire.example.com",
        validation_alias="EMAIL_FROM_ADDRESS",
    )
    email_from_name: str = Field(default="TRANSPIRE", validation_alias="EMAIL_FROM_NAME")
    public_app_url: str = Field(
        default="http://localhost:3000",
        validation_alias="PUBLIC_APP_URL",
    )
    public_api_url: str = Field(
        default="http://localhost:8000/api/v1",
        validation_alias="PUBLIC_API_URL",
    )
    fx_api_base_url: str = Field(
        default="https://api.frankfurter.dev/v2",
        validation_alias="FX_API_BASE_URL",
    )
    fx_cache_minutes: int = Field(default=360, validation_alias="FX_CACHE_MINUTES")
    smtp_host: str = Field(default="", validation_alias="SMTP_HOST")
    smtp_port: int = Field(default=587, validation_alias="SMTP_PORT")
    smtp_username: str = Field(default="", validation_alias="SMTP_USERNAME")
    smtp_password: SecretStr = Field(default=SecretStr(""), validation_alias="SMTP_PASSWORD")
    smtp_start_tls: bool = Field(default=True, validation_alias="SMTP_START_TLS")
    smtp_use_tls: bool = Field(default=False, validation_alias="SMTP_USE_TLS")
    smtp_timeout_seconds: float = Field(default=15.0, validation_alias="SMTP_TIMEOUT_SECONDS")
    session_cookie_name: str = Field(
        default="transpire_session",
        validation_alias="SESSION_COOKIE_NAME",
    )
    csrf_cookie_name: str = Field(
        default="transpire_csrf",
        validation_alias="CSRF_COOKIE_NAME",
    )
    sso_selection_cookie_name: str = Field(
        default="transpire_sso_selection",
        validation_alias="SSO_SELECTION_COOKIE_NAME",
    )
    session_cookie_secure: bool = Field(
        default=False,
        validation_alias="SESSION_COOKIE_SECURE",
    )
    session_hours: int = Field(default=12, validation_alias="SESSION_HOURS")
    remembered_session_days: int = Field(
        default=30,
        validation_alias="REMEMBERED_SESSION_DAYS",
    )
    password_reset_minutes: int = Field(
        default=30,
        validation_alias="PASSWORD_RESET_MINUTES",
    )
    invitation_expiry_hours: int = Field(
        default=48,
        validation_alias="INVITATION_EXPIRY_HOURS",
    )
    check_in_reminder_cooldown_hours: int = Field(
        default=72,
        ge=1,
        validation_alias="CHECK_IN_REMINDER_COOLDOWN_HOURS",
    )
    sign_in_rate_limit: int = Field(default=10, validation_alias="SIGN_IN_RATE_LIMIT")
    # Failed sign-ins from one address across all accounts, so one source cannot try a
    # common password against every account. Only failures count, so many people behind
    # one office address can still sign in.
    sign_in_failures_per_ip_limit: int = Field(
        default=50, ge=1, validation_alias="SIGN_IN_FAILURES_PER_IP_LIMIT"
    )
    # Reset requests for one account from any address; the per-address limit alone can be
    # sidestepped by changing address.
    password_reset_account_rate_limit: int = Field(
        default=5, ge=1, validation_alias="PASSWORD_RESET_ACCOUNT_RATE_LIMIT"
    )
    password_reset_rate_limit: int = Field(
        default=5,
        validation_alias="PASSWORD_RESET_RATE_LIMIT",
    )
    auth_rate_window_seconds: int = Field(
        default=900,
        validation_alias="AUTH_RATE_WINDOW_SECONDS",
    )
    auth_rate_block_seconds: int = Field(
        default=900,
        validation_alias="AUTH_RATE_BLOCK_SECONDS",
    )
    account_lockout_attempts: int = Field(
        default=5,
        validation_alias="ACCOUNT_LOCKOUT_ATTEMPTS",
    )
    account_lockout_minutes: int = Field(
        default=15,
        validation_alias="ACCOUNT_LOCKOUT_MINUTES",
    )
    workspace_selection_minutes: int = Field(
        default=5,
        validation_alias="WORKSPACE_SELECTION_MINUTES",
    )
    entra_client_id: str = Field(default="", validation_alias="ENTRA_CLIENT_ID")
    entra_client_secret: SecretStr = Field(
        default=SecretStr(""), validation_alias="ENTRA_CLIENT_SECRET"
    )
    oidc_state_minutes: int = Field(default=10, validation_alias="OIDC_STATE_MINUTES")
    sso_recovery_minutes: int = Field(default=15, validation_alias="SSO_RECOVERY_MINUTES")
    outbox_encryption_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias="OUTBOX_ENCRYPTION_KEY",
    )
    outbox_max_attempts: int = Field(
        default=5,
        validation_alias="OUTBOX_MAX_ATTEMPTS",
    )
    outbox_retry_base_seconds: int = Field(
        default=30,
        validation_alias="OUTBOX_RETRY_BASE_SECONDS",
    )
    outbox_lease_seconds: int = Field(
        default=300,
        validation_alias="OUTBOX_LEASE_SECONDS",
    )
    # File storage. "s3" uploads go straight from the browser to a private bucket through
    # short-lived signed POST forms; the server reaches the bucket with its EC2 instance role
    # (IMDSv2), never with access keys. "local" keeps files on disk for development only.
    storage_backend: str = Field(default="local", validation_alias="STORAGE_BACKEND")
    storage_bucket: str = Field(default="", validation_alias="S3_BUCKET")
    storage_region: str = Field(default="ap-south-1", validation_alias="S3_REGION")
    storage_kms_key_id: str = Field(default="", validation_alias="S3_KMS_KEY_ARN")
    # Optional folder in front of every key, e.g. "qa". The bucket's IAM policy and lifecycle
    # rules cover "tenants/*", so leave this empty unless IT has widened them.
    storage_prefix: str = Field(default="", validation_alias="S3_PREFIX")
    # Only for S3-compatible test servers (moto, MinIO); empty means real AWS.
    storage_endpoint_url: str = Field(default="", validation_alias="S3_ENDPOINT_URL")
    # When true, a file can only be opened once GuardDuty has tagged it
    # GuardDutyMalwareScanStatus=NO_THREATS_FOUND. Turn on once Malware Protection is enabled.
    storage_require_malware_scan: bool = Field(
        default=False, validation_alias="S3_REQUIRE_MALWARE_SCAN"
    )
    storage_local_dir: str = Field(
        default=str(REPO_ROOT / "backend" / "file" / "storage"),
        validation_alias="STORAGE_LOCAL_DIR",
    )
    storage_url_seconds: int = Field(
        default=300, ge=30, le=3600, validation_alias="STORAGE_URL_SECONDS"
    )
    # Learning Center videos are played from one signed link while the viewer watches and
    # seeks, so it must outlive a long pause. Guides hold no tenant data.
    learning_media_url_seconds: int = Field(
        default=14400, ge=300, le=43200, validation_alias="LEARNING_MEDIA_URL_SECONDS"
    )
    # Platform ceilings. A Workspace Admin can tighten these, never raise them. The bucket
    # was agreed with IT for files up to 5 MB.
    attachment_max_file_mb: int = Field(
        default=5, ge=1, le=100, validation_alias="ATTACHMENT_MAX_FILE_MB"
    )
    attachment_max_files: int = Field(
        default=10, ge=1, le=50, validation_alias="ATTACHMENT_MAX_FILES"
    )
    # LibreOffice's soffice, used to turn Excel/PowerPoint attachments into PDF for viewing.
    # Empty: look it up on PATH (and the macOS app bundle). Not found: Office uploads are off.
    office_converter_path: str = Field(default="", validation_alias="OFFICE_CONVERTER_PATH")
    development_tenant_slug: str = Field(
        default="transpire-local",
        validation_alias="DEV_TENANT_SLUG",
    )
    development_tenant_name: str = Field(
        default="TRANSPIRE Local",
        validation_alias="DEV_TENANT_NAME",
    )
    development_admin_email: EmailStr = Field(
        default="admin@transpire.example.com",
        validation_alias="DEV_ADMIN_EMAIL",
    )
    development_admin_name: str = Field(
        default="TRANSPIRE Administrator",
        validation_alias="DEV_ADMIN_NAME",
    )
    development_admin_password: SecretStr = Field(
        default=SecretStr(""),
        validation_alias="DEV_ADMIN_PASSWORD",
    )

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def trusted_hosts(self) -> list[str]:
        return [host.strip() for host in self.allowed_hosts.split(",") if host.strip()]

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.environment.casefold() != "production":
            return self
        if not self.session_cookie_secure:
            raise ValueError("SESSION_COOKIE_SECURE must be true in production")
        if not self.outbox_encryption_key.get_secret_value():
            raise ValueError("OUTBOX_ENCRYPTION_KEY is required in production")
        if "*" in self.trusted_hosts:
            raise ValueError("ALLOWED_HOSTS cannot contain * in production")
        if self.storage_backend.casefold() == "local":
            raise ValueError("STORAGE_BACKEND=local keeps files inside the container; use s3")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
