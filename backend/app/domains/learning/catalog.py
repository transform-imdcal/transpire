"""Which Learning Center files exist. Keys are only ever built from these names."""

from dataclasses import dataclass

from app.core.config import Settings

MB = 1024 * 1024


@dataclass(frozen=True)
class MediaSpec:
    label: str
    content_type: str
    max_bytes: int

    def looks_valid(self, head: bytes) -> bool:
        """The file's first bytes match its type, so a renamed file can't stand in for a video."""
        if self.content_type == "video/mp4":
            return head[4:8] == b"ftyp"
        if self.content_type == "image/jpeg":
            return head.startswith(b"\xff\xd8\xff")
        return False


# Every guide has the same three files (see frontend/lib/learn/guides).
MEDIA_FILES: dict[str, MediaSpec] = {
    "video-1080.mp4": MediaSpec("Video, 1080p", "video/mp4", 150 * MB),
    "video-720.mp4": MediaSpec("Video, 720p (phones)", "video/mp4", 100 * MB),
    "poster.jpg": MediaSpec("Poster image", "image/jpeg", 2 * MB),
}

# Add a guide's slug here when its page ships in the frontend.
GUIDES: tuple[str, ...] = ("submit-an-idea",)


def media_spec(guide: str, file: str) -> MediaSpec | None:
    return MEDIA_FILES.get(file) if guide in GUIDES else None


def media_key(settings: Settings, guide: str, file: str) -> tuple[str, str] | None:
    """The object key and content type of a known guide file, or None."""
    spec = media_spec(guide, file)
    if spec is None:
        return None
    prefix = settings.storage_prefix.strip().strip("/")
    key = f"learning/{guide}/{file}"
    return (f"{prefix}/{key}" if prefix else key), spec.content_type
