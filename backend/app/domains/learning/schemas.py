from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class LearningMediaFile(BaseModel):
    file: str
    label: str
    content_type: str
    max_bytes: int
    size_bytes: int | None
    uploaded_at: datetime | None


class LearningGuideMedia(BaseModel):
    slug: str
    files: list[LearningMediaFile]


class LearningMediaList(BaseModel):
    storage: Literal["s3", "local"]
    guides: list[LearningGuideMedia]


class LearningUploadCommand(BaseModel):
    size_bytes: int = Field(gt=0)


class LearningUploadForm(BaseModel):
    target: Literal["s3", "api"]
    url: str
    fields: dict[str, str]


GuideStateValue = Literal["on", "off", "deleted"]


class LearningGuideStates(BaseModel):
    """Per-workspace guide states. Guides not listed are on."""

    states: dict[str, GuideStateValue]


class LearningGuideStateCommand(BaseModel):
    state: GuideStateValue
