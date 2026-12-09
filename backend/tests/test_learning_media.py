"""Learning Center media: only listed guide files are reachable, S3 links stream with Range,
and signed-in users are redirected to them. The last test needs the integration database."""

import asyncio
import base64
import json
import os
from pathlib import Path

import httpx
import pytest

from app.core.config import Settings, get_settings
from app.core.storage import LocalStorage, S3Storage
from app.domains.learning.catalog import media_key
from app.main import app
from tests.test_file_storage import moto_endpoint  # noqa: F401  (fixture)

BUCKET = "transpire-test-learning"
UPLOAD_BUCKET = "transpire-test-learning-uploads"


def test_only_listed_guide_files_resolve() -> None:
    settings = Settings(S3_PREFIX="")
    assert media_key(settings, "submit-an-idea", "video-1080.mp4") == (
        "learning/submit-an-idea/video-1080.mp4",
        "video/mp4",
    )
    assert media_key(settings, "submit-an-idea", "poster.jpg")[1] == "image/jpeg"
    for guide, file in [
        ("submit-an-idea", "../../tenants/x/original"),
        ("submit-an-idea", "notes.txt"),
        ("unknown-guide", "video-1080.mp4"),
        ("../tenants", "video-1080.mp4"),
    ]:
        assert media_key(settings, guide, file) is None


def test_media_key_honours_storage_prefix() -> None:
    settings = Settings(S3_PREFIX="/qa/")
    assert media_key(settings, "submit-an-idea", "video-720.mp4")[0] == (
        "qa/learning/submit-an-idea/video-720.mp4"
    )


@pytest.mark.asyncio
async def test_local_storage_has_no_signed_media_link(tmp_path: Path) -> None:
    assert (
        await LocalStorage(str(tmp_path)).media_url("learning/x/poster.jpg", "image/jpeg", 600)
        is None
    )


@pytest.mark.asyncio
async def test_s3_media_link_streams_byte_ranges(
    moto_endpoint: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    storage = S3Storage(
        Settings(STORAGE_BACKEND="s3", S3_BUCKET=BUCKET, S3_ENDPOINT_URL=moto_endpoint)
    )
    await asyncio.to_thread(
        storage.client.create_bucket,
        Bucket=BUCKET,
        CreateBucketConfiguration={"LocationConstraint": "ap-south-1"},
    )
    body = bytes(range(256)) * 64
    key = "learning/submit-an-idea/video-720.mp4"
    await asyncio.to_thread(storage.client.put_object, Bucket=BUCKET, Key=key, Body=body)

    url = await storage.media_url(key, "video/mp4", 14400)
    assert "X-Amz-Expires=14400" in url and "X-Amz-Signature" in url
    async with httpx.AsyncClient() as client:
        part = await client.get(url, headers={"Range": "bytes=100-199"})
    assert part.status_code == 206
    assert part.headers["content-type"] == "video/mp4"
    assert part.content == body[100:200]


@pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)
@pytest.mark.asyncio
async def test_signed_in_users_are_redirected_to_the_bucket(
    moto_endpoint: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    settings = get_settings()
    for name, value in {
        "storage_backend": "s3",
        "storage_bucket": BUCKET,
        "storage_endpoint_url": moto_endpoint,
        "storage_prefix": "",
    }.items():
        monkeypatch.setattr(settings, name, value)
    prefix = f"/api/v1/t/{settings.development_tenant_slug}"
    path = f"{prefix}/learning-media/submit-an-idea/poster.jpg"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        assert (await client.get(path)).status_code == 401
        await client.post(
            f"{prefix}/auth/sign-in",
            json={
                "email": str(settings.development_admin_email),
                "password": settings.development_admin_password.get_secret_value(),
            },
        )
        assert (
            await client.get(f"{prefix}/learning-media/submit-an-idea/secrets.txt")
        ).status_code == 404
        redirected = await client.get(path)
    assert redirected.status_code == 307
    assert redirected.headers["cache-control"] == "no-store"
    location = redirected.headers["location"]
    assert location.startswith(f"{moto_endpoint}/{BUCKET}/learning/submit-an-idea/poster.jpg?")
    assert "response-content-type=image%2Fjpeg" in location


MP4_HEAD = b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00"


def test_file_signatures_are_checked() -> None:
    from app.domains.learning.catalog import MEDIA_FILES

    video, poster = MEDIA_FILES["video-1080.mp4"], MEDIA_FILES["poster.jpg"]
    assert video.looks_valid(MP4_HEAD)
    assert not video.looks_valid(b"%PDF-1.7 pretending")
    assert poster.looks_valid(b"\xff\xd8\xff\xe0rest")
    assert not poster.looks_valid(MP4_HEAD)


@pytest.mark.asyncio
async def test_s3_learning_upload_form_stat_and_head(
    moto_endpoint: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    storage = S3Storage(
        Settings(STORAGE_BACKEND="s3", S3_BUCKET=UPLOAD_BUCKET, S3_ENDPOINT_URL=moto_endpoint)
    )
    await asyncio.to_thread(
        storage.client.create_bucket,
        Bucket=UPLOAD_BUCKET,
        CreateBucketConfiguration={"LocationConstraint": "ap-south-1"},
    )
    key = "learning/submit-an-idea/video-720.mp4"
    assert await storage.stat(key) is None
    body = MP4_HEAD + b"\x00" * 4096
    form = await storage.upload_form(
        key=key, content_type="video/mp4", max_bytes=len(body), upload_path="unused"
    )
    # The form is bound to this key, type and the declared size (moto doesn't enforce the
    # size; AWS does), so check the signed policy itself.
    policy = json.loads(base64.b64decode(form.fields["policy"]))
    assert ["content-length-range", 1, len(body)] in policy["conditions"]
    assert {"Content-Type": "video/mp4"} in policy["conditions"]
    async with httpx.AsyncClient() as client:
        posted = await client.post(
            form.url, data=form.fields, files={"file": ("v.mp4", body, "video/mp4")}
        )
        assert posted.status_code in (200, 204), posted.text
    stored = await storage.stat(key)
    assert stored is not None and stored.size == len(body) and stored.modified is not None
    assert await storage.read_head(key, 16) == MP4_HEAD


@pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)
@pytest.mark.asyncio
async def test_platform_admin_uploads_guide_media(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    for name, value in {
        "storage_backend": "local",
        "storage_local_dir": str(tmp_path),
        "storage_prefix": "",
    }.items():
        monkeypatch.setattr(settings, name, value)
    prefix = f"/api/v1/t/{settings.development_tenant_slug}"
    base = f"{prefix}/platform/learning-media/submit-an-idea/video-720.mp4"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        assert (await client.get(f"{prefix}/platform/learning-media")).status_code == 401
        await client.post(
            f"{prefix}/auth/sign-in",
            json={
                "email": str(settings.development_admin_email),
                "password": settings.development_admin_password.get_secret_value(),
            },
        )
        h = {"X-CSRF-Token": client.cookies.get(settings.csrf_cookie_name) or ""}

        listed = (await client.get(f"{prefix}/platform/learning-media")).json()
        assert listed["storage"] == "local"
        assert listed["guides"][0]["files"][1]["size_bytes"] is None

        too_big = await client.post(
            f"{base}/upload", json={"size_bytes": 500 * 1024 * 1024}, headers=h
        )
        assert too_big.status_code == 422

        # A file that isn't a video is removed on completion.
        form = (await client.post(f"{base}/upload", json={"size_bytes": 9}, headers=h)).json()
        assert form["target"] == "api"
        await client.put(f"{prefix}{form['url']}", content=b"%PDF-1.7", headers=h)
        rejected = await client.post(f"{base}/complete", headers=h)
        assert rejected.status_code == 422
        assert not (tmp_path / "learning/submit-an-idea/video-720.mp4").exists()

        body = MP4_HEAD + b"\x00" * 64
        await client.put(f"{prefix}{form['url']}", content=body, headers=h)
        done = await client.post(f"{base}/complete", headers=h)
        assert done.status_code == 200 and done.json()["size_bytes"] == len(body)
        streamed = await client.get(f"{prefix}/learning-media/submit-an-idea/video-720.mp4")
        assert streamed.status_code == 200 and streamed.content == body
