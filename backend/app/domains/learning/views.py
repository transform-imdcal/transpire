"""Learning Center media: guide videos and posters kept in the private bucket.

One copy under ``learning/{guide}/{file}`` serves every workspace.

* Viewers: signed-in users are sent to a signed S3 link (like attachment previews), so the
  video streams straight from the bucket and never passes through the API.
* Platform administrators upload new versions from Administration → Learning media: the
  browser posts the file straight to S3 with a signed form, then the API checks it.

Only the guides and files in ``catalog`` can be reached: keys are never built from free text.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request, status
from fastapi.responses import FileResponse, RedirectResponse, Response

from app.core.config import Settings
from app.core.storage import Storage, StorageNotConfiguredError, get_storage
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.audit.controllers import record_audit_event
from app.domains.identity.dependencies import (
    AuthenticatedIdentity,
    PlatformAdminIdentity,
    SessionDependency,
    SettingsDependency,
    TenantDependency,
)
from app.domains.learning.catalog import GUIDES, MEDIA_FILES, MediaSpec, media_key, media_spec
from app.domains.learning.schemas import (
    LearningGuideMedia,
    LearningMediaFile,
    LearningMediaList,
    LearningUploadCommand,
    LearningUploadForm,
)

router = APIRouter(tags=["learning"])

GuideName = Annotated[str, Path(max_length=64)]
FileName = Annotated[str, Path(max_length=64)]


def _storage(settings: Settings) -> Storage:
    try:
        return get_storage(settings)
    except StorageNotConfiguredError as error:
        raise HTTPException(503, "File storage isn't set up for this environment yet.") from error


def _known(settings: Settings, guide: str, file: str) -> tuple[str, MediaSpec]:
    found = media_key(settings, guide, file)
    spec = media_spec(guide, file)
    if found is None or spec is None:
        raise HTTPException(404, "Guide file not found.")
    return found[0], spec


@router.get("/learning-media/{guide}/{file}", response_model=None)
async def open_learning_media(
    guide: GuideName,
    file: FileName,
    identity: AuthenticatedIdentity,
    settings: SettingsDependency,
) -> Response:
    key, spec = _known(settings, guide, file)
    storage = _storage(settings)
    url = await storage.media_url(key, spec.content_type, settings.learning_media_url_seconds)
    if url:
        # Never cached: a stored redirect would outlive the signed link it points to.
        return RedirectResponse(url, status_code=307, headers={"Cache-Control": "no-store"})

    path = storage.path(key)
    if not path.is_file():
        raise HTTPException(404, "Guide file not found.")
    return FileResponse(
        path, media_type=spec.content_type, headers={"Cache-Control": "private, max-age=3600"}
    )


@router.get("/platform/learning-media", response_model=LearningMediaList)
async def list_learning_media(
    _: PlatformAdminIdentity, settings: SettingsDependency
) -> LearningMediaList:
    storage = _storage(settings)
    guides = []
    for guide in GUIDES:
        files = []
        for file, spec in MEDIA_FILES.items():
            key, _type = media_key(settings, guide, file) or ("", "")
            stored = await storage.stat(key)
            files.append(
                LearningMediaFile(
                    file=file,
                    label=spec.label,
                    content_type=spec.content_type,
                    max_bytes=spec.max_bytes,
                    size_bytes=stored.size if stored else None,
                    uploaded_at=stored.modified if stored else None,
                )
            )
        guides.append(LearningGuideMedia(slug=guide, files=files))
    return LearningMediaList(storage=storage.backend, guides=guides)


@router.post(
    "/platform/learning-media/{guide}/{file}/upload",
    response_model=LearningUploadForm,
    status_code=status.HTTP_201_CREATED,
)
async def begin_learning_upload(
    guide: GuideName,
    file: FileName,
    command: LearningUploadCommand,
    _: PlatformAdminIdentity,
    settings: SettingsDependency,
) -> LearningUploadForm:
    key, spec = _known(settings, guide, file)
    if command.size_bytes > spec.max_bytes:
        limit = spec.max_bytes // (1024 * 1024)
        raise HTTPException(422, f"{spec.label} can be at most {limit} MB.")
    storage = _storage(settings)
    # The signed form only accepts this key, this type and at most the declared size.
    form = await storage.upload_form(
        key=key,
        content_type=spec.content_type,
        max_bytes=command.size_bytes,
        upload_path=f"/platform/learning-media/{guide}/{file}/content",
    )
    return LearningUploadForm(target=form.target, url=form.url, fields=form.fields)


@router.put(
    "/platform/learning-media/{guide}/{file}/content", status_code=status.HTTP_204_NO_CONTENT
)
async def receive_learning_upload(
    guide: GuideName,
    file: FileName,
    request: Request,
    _: PlatformAdminIdentity,
    settings: SettingsDependency,
) -> None:
    """Development-only stand-in for the S3 upload form."""
    key, spec = _known(settings, guide, file)
    storage = _storage(settings)
    if storage.backend != "local":
        raise HTTPException(404, "Upload straight to storage with the signed form.")
    try:
        await storage.write_stream(key, request.stream(), spec.max_bytes)
    except ValueError as error:
        raise HTTPException(422, "The file is larger than allowed.") from error


@router.post("/platform/learning-media/{guide}/{file}/complete", response_model=LearningMediaFile)
async def finish_learning_upload(
    guide: GuideName,
    file: FileName,
    identity: PlatformAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> LearningMediaFile:
    key, spec = _known(settings, guide, file)
    storage = _storage(settings)
    stored = await storage.stat(key)
    if stored is None:
        raise HTTPException(409, "The upload hasn't arrived. Try again.")
    if not spec.looks_valid(await storage.read_head(key, 16)):
        await storage.delete([key])
        kind = "an MP4 video" if spec.content_type == "video/mp4" else "a JPEG image"
        raise HTTPException(
            422, f"That file isn't {kind}. It was removed; nothing changed for viewers."
        )

    async with session.begin():
        await apply_tenant_to_transaction(session, tenant.tenant_id)
        record_audit_event(
            session,
            tenant_id=tenant.tenant_id,
            actor_user_id=identity.user.id,
            subject_user_id=None,
            event_type="learning_media.uploaded",
            entity_type="learning_media",
            entity_id=None,
            entity_reference=f"{guide}/{file}",
            summary=f"{identity.user.display_name} uploaded {spec.label.lower()} for the {guide} guide",
            details={"guide": guide, "file": file, "size_bytes": stored.size},
        )
    return LearningMediaFile(
        file=file,
        label=spec.label,
        content_type=spec.content_type,
        max_bytes=spec.max_bytes,
        size_bytes=stored.size,
        uploaded_at=stored.modified,
    )
