import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator


def _clean_domains(domains: list[str]) -> list[str]:
    cleaned = []
    for domain in domains:
        value = domain.strip().casefold().lstrip("@")
        if value and value not in cleaned:
            cleaned.append(value)
    return cleaned


class SourceCommand(BaseModel):
    """Create a source, or change its name and file-handling rules."""

    name: str = Field(min_length=1, max_length=120)
    # Empty means any domain. Otherwise only these company domains get accounts.
    allowed_email_domains: list[str] = Field(default_factory=list, max_length=20)
    # Block a file when more than this share of the source's active employees disappears.
    max_drop_percent: int = Field(default=10, ge=1, le=100)
    retention_days: int = Field(default=90, ge=1, le=3650)
    # e.g. ``Dishman_HR_*`` (pattern) or ``HR_Master.xlsx`` (exact). Empty accepts any name.
    file_name_pattern: str = Field(default="", max_length=120)
    file_name_match: str = Field(default="pattern", pattern="^(pattern|exact)$")

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Enter a name.")
        return value

    @field_validator("allowed_email_domains")
    @classmethod
    def clean_domains(cls, domains: list[str]) -> list[str]:
        return _clean_domains(domains)

    @field_validator("file_name_pattern")
    @classmethod
    def clean_pattern(cls, value: str) -> str:
        value = value.strip()
        if any(character in value for character in "/\\") or ".." in value:
            raise ValueError("Enter a file name, without folders.")
        return value

    @model_validator(mode="after")
    def check_rule(self) -> "SourceCommand":
        rule = self.file_name_pattern
        if self.file_name_match == "pattern" and rule:
            if any(character in rule for character in "[]"):
                raise ValueError("A pattern can use letters, numbers, * and ? only.")
            if rule.strip("*?. ") == "":
                raise ValueError("A pattern needs at least one letter or number.")
        return self


class UnresolvedReference(BaseModel):
    employee_id: str
    name: str
    roles: list[str]
    employees: int


class DirectorySourceView(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    is_primary: bool
    allowed_email_domains: list[str]
    max_drop_percent: int
    retention_days: int
    file_name_pattern: str = ""
    file_name_match: str = "pattern"
    column_mapping: dict[str, str] | None
    sftp_enabled: bool
    sftp_host: str
    inbox_folder: str
    inbox_waiting: list[str]
    employees_active: int
    employees_missing: int
    employees_left: int
    last_applied_at: datetime | None
    last_run_status: str | None
    # Stable colour slot (0-5) for the organisation, by the order sources were added.
    colour: int = 0


class DirectoryOverview(BaseModel):
    sources: list[DirectorySourceView]
    employees_active: int
    employees_missing: int
    employees_left: int
    employees_with_account: int
    employees_awaiting: int
    last_applied_at: datetime | None
    unresolved: list[UnresolvedReference]


class MappingField(BaseModel):
    key: str
    label: str
    required: bool


class MappingPreview(BaseModel):
    """A sample file's columns and the mapping TRANSPIRE suggests for them."""

    headers: list[str]
    rows: int
    suggested: dict[str, str]
    current: dict[str, str] | None
    fields: list[MappingField]


class MappingCommand(BaseModel):
    headers: list[str] = Field(min_length=1, max_length=300)
    mapping: dict[str, str]


class DepartmentChoices(BaseModel):
    # "hr": the source's HR file has departments, only those can be chosen.
    # "admin": it has none; administrators keep the list (``added``) themselves.
    origin: str
    choices: list[str]
    added: list[str]


class DepartmentNameCommand(BaseModel):
    name: str = Field(min_length=1, max_length=200)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Enter a department name.")
        return value


class DepartmentRenameCommand(DepartmentNameCommand):
    previous: str = Field(min_length=1, max_length=200)


class EmployeeDepartmentCommand(BaseModel):
    # None goes back to the HR department.
    department: str | None = Field(default=None, max_length=200)


class DirectoryRunSummary(BaseModel):
    id: uuid.UUID
    source_id: uuid.UUID
    file_name: str
    source: str
    status: str
    created_at: datetime
    summary: dict[str, object]
    report: dict[str, object]


class DirectoryEmployeeSummary(BaseModel):
    employee_id: str
    display_name: str
    email: str | None
    location: str
    # The department in use: an administrator's edit when there is one, else HR's.
    department: str
    hr_department: str
    department_edited: bool = False
    sub_department: str
    source_id: uuid.UUID
    organisation: str
    manager_employee_id: str | None
    manager_name: str | None
    hod_employee_id: str | None
    hod_name: str | None
    status: str
    has_account: bool
    access_review: str
    # Whether anyone reports to this employee (reporting manager or HoD), so approvals
    # depend on them having an account.
    is_approver: bool = False


class VerifyEmployeesCommand(BaseModel):
    employee_ids: list[str] = Field(min_length=1, max_length=500)
    role_key: str = Field(default="idea_submitter", pattern="^(viewer|idea_submitter)$")


class ExcludeEmployeesCommand(BaseModel):
    employee_ids: list[str] = Field(min_length=1, max_length=500)


class VerifyOutcome(BaseModel):
    employee_id: str
    name: str
    reason: str | None = None


class VerifyEmployeesResult(BaseModel):
    invited: list[VerifyOutcome]
    linked: list[VerifyOutcome]
    skipped: list[VerifyOutcome]


class SftpSourceView(BaseModel):
    """What administrators see. The secret is never returned, only whether one is stored."""

    source_id: uuid.UUID
    enabled: bool
    host: str
    port: int
    username: str
    auth_method: str
    has_secret: bool
    remote_path: str
    trusted_fingerprint: str | None
    presented_fingerprint: str | None
    key_awaiting_trust: bool
    last_run_at: datetime | None
    last_status: str | None
    last_message: str | None


class SftpSourceCommand(BaseModel):
    enabled: bool = False
    host: str = Field(default="", max_length=255)
    port: int = Field(default=22, ge=1, le=65535)
    username: str = Field(default="", max_length=120)
    auth_method: str = Field(default="password", pattern="^(password|private_key)$")
    # Leave empty to keep the stored password or key.
    secret: str | None = Field(default=None, max_length=16000)
    remote_path: str = Field(default="", max_length=500)


class TrustHostKeyCommand(BaseModel):
    fingerprint: str = Field(min_length=10, max_length=200)


class SftpActionResult(BaseModel):
    ok: bool
    message: str
    source: SftpSourceView
    run: DirectoryRunSummary | None = None
