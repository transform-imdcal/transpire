import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator


class ProfileSettings(BaseModel):
    email_idea_updates: bool = True
    email_approval_updates: bool = True
    # Email types (communications.policy keys) this person turned off. The workspace's
    # notification policy decides which ones they may turn off.
    email_opt_outs: list[str] = Field(default_factory=list, max_length=40)
    compact_lists: bool = False
    timezone: Literal[
        "Asia/Kolkata", "UTC", "Europe/London", "America/New_York", "Asia/Singapore"
    ] = "Asia/Kolkata"

    @field_validator("email_opt_outs")
    @classmethod
    def _known_emails(cls, value: list[str]) -> list[str]:
        from app.domains.communications.policy import BY_KEY

        return sorted({key for key in value if key in BY_KEY})


TourId = Literal["platform", "submit_idea"]


class TourProgress(BaseModel):
    """Highest version of each guided tour the person has finished or skipped."""

    seen: dict[str, int] = Field(default_factory=dict)


class TourSeenCommand(BaseModel):
    version: int = Field(ge=1, le=1000)


class ProfileUpdateCommand(BaseModel):
    display_name: str = Field(min_length=2, max_length=200)
    settings: ProfileSettings
    # Left out by older clients: then the site and department stay as they are.
    site_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None


class OrgOption(BaseModel):
    id: uuid.UUID
    name: str
    site_ids: list[uuid.UUID] = Field(default_factory=list)
    applies_to_all_sites: bool = False


class ContributionDay(BaseModel):
    date: date
    count: int = Field(ge=0)


class ProfileSummary(BaseModel):
    display_name: str
    email: EmailStr
    tenant_name: str
    roles: list[str]
    settings: ProfileSettings
    contributions: list[ContributionDay]
    total_ideas: int
    submitted_ideas: int
    has_photo: bool
    avatar_updated_at: datetime | None
    site_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    # "hr" when the HR file set them, "self" when the person did.
    org_source: str = ""
    # Linked to a current HR record: site and department come from HR and are read-only.
    hr_managed: bool = False
    # The HR record carries the person's own name: the name is read-only too.
    name_from_hr: bool = False
    sites: list[OrgOption] = Field(default_factory=list)
    departments: list[OrgOption] = Field(default_factory=list)


class ProfilePhotoResult(BaseModel):
    message: str = "Profile photo updated."
    avatar_updated_at: datetime
