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
    # Show this year's savings on the public profile colleagues open. Off unless chosen.
    show_savings_on_profile: bool = False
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


class PublicContribution(BaseModel):
    """This financial year, counted as the leaderboard counts it."""

    financial_year: int  # 2026 means FY 2026–27 (April 2026 to March 2027)
    submitted: int
    approved: int
    implemented: int
    endorsements_received: int
    # ₹ lakhs. None unless the person chose to show it and the viewer may see financials.
    savings_lakhs: float | None = None
    calendar: list[ContributionDay]


class PublicStanding(BaseModel):
    rank: int | None
    people_ranked: int
    ranked_by: Literal["savings", "delivery"]


class SharedIdea(BaseModel):
    id: uuid.UUID
    reference: str
    title: str
    status: str
    viewer_role: str  # owner | team | endorser
    person_role: str


class ProfileActionIdea(BaseModel):
    """One of the viewer's own ideas, and whether it can go to this person."""

    id: uuid.UUID
    reference: str
    title: str
    status: str
    endorse_blocked: str | None = None
    team_blocked: str | None = None


class PublicProfile(BaseModel):
    user_id: uuid.UUID
    display_name: str
    email: EmailStr
    role: str
    site: str | None = None
    department: str | None = None
    organisation: str | None = None
    has_photo: bool
    photo_version: int | None = None
    # Coarse on purpose: the day of the latest sign-in, never the time.
    last_signed_in_on: date | None = None
    active: bool
    is_me: bool
    contribution: PublicContribution
    standing: PublicStanding
    shared_ideas: list[SharedIdea] = Field(default_factory=list)
    # The viewer's own ideas for "Ask to endorse" and "Invite to team"; empty when the
    # viewer can't ask (a Viewer, or their own profile) or the person can't take part.
    my_ideas: list[ProfileActionIdea] = Field(default_factory=list)
    can_request: bool = False


class TeamInviteCommand(BaseModel):
    idea_id: uuid.UUID


class MyWork(BaseModel):
    """An idea (and its project, once there is one) the signed-in person is part of."""

    idea_id: uuid.UUID
    reference: str
    title: str
    status: str
    role: str  # owner | team | endorser
    project_id: uuid.UUID | None = None
    project_reference: str | None = None
    project_status: str | None = None
    updated_at: datetime


class OwnOverview(BaseModel):
    """What only the person sees on their own profile."""

    # ₹ lakhs this financial year, whatever the profile's savings setting says.
    savings_lakhs: float | None = None
    savings_public: bool
    drafts: int
    endorsement_requests: int
    join_requests: int
    endorsements_given: int
    last_signed_in_at: datetime | None = None
    work: list[MyWork] = Field(default_factory=list)
