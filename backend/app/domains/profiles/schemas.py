import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class ProfileSettings(BaseModel):
    email_idea_updates: bool = True
    email_approval_updates: bool = True
    compact_lists: bool = False
    timezone: Literal[
        "Asia/Kolkata", "UTC", "Europe/London", "America/New_York", "Asia/Singapore"
    ] = "Asia/Kolkata"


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
    # "hr" when the HR file set them, "self" when the person did; the next HR file wins.
    org_source: str = ""
    sites: list[OrgOption] = Field(default_factory=list)
    departments: list[OrgOption] = Field(default_factory=list)


class ProfilePhotoResult(BaseModel):
    message: str = "Profile photo updated."
    avatar_updated_at: datetime
