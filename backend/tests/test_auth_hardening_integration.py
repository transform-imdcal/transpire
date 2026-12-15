import os
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.database import session_factory
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.communications.models import EmailDelivery
from app.domains.communications.security import decrypt_template_data
from app.domains.identity.models import User
from app.main import app
from tests.test_workspace_roles_integration import _latest_invitation_token

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)

PASSWORD = "Secure-hardening-password#2026"
NEW_PASSWORD = "Secure-hardening-password#2027"


def _client(ip: str = "127.0.0.1") -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(ip, 1234)), base_url="http://localhost"
    )


async def _provision(email: str, names: list[str]) -> dict[str, uuid.UUID]:
    """Workspaces whose first owner is `email`, with the invitations accepted."""
    settings = get_settings()
    platform_prefix = f"/api/v1/t/{settings.development_tenant_slug}"
    tenants: dict[str, uuid.UUID] = {}
    async with _client() as platform:
        await platform.post(
            f"{platform_prefix}/auth/sign-in",
            json={
                "email": str(settings.development_admin_email),
                "password": settings.development_admin_password.get_secret_value(),
            },
        )
        csrf = {"X-CSRF-Token": platform.cookies.get(settings.csrf_cookie_name) or ""}
        for slug in names:
            provisioned = await platform.post(
                f"{platform_prefix}/platform/tenants",
                json={
                    "slug": slug,
                    "name": slug,
                    "first_admin_email": email,
                    "first_admin_name": "Hardening Owner",
                },
                headers=csrf,
            )
            assert provisioned.status_code == 201, provisioned.text
            tenants[slug] = uuid.UUID(provisioned.json()["id"])
            token = await _latest_invitation_token(tenants[slug], email)
            async with _client() as invitee:
                accepted = await invitee.post(
                    "/api/v1/auth/invitations/accept",
                    json={"token": token, "new_password": PASSWORD},
                )
                assert accepted.status_code == 200, accepted.text
    return tenants


async def _reset_token(tenants: dict[str, uuid.UUID], email: str) -> tuple[str, str]:
    settings = get_settings()
    for slug, tenant_id in tenants.items():
        async with session_factory() as session, session.begin():
            await apply_tenant_to_transaction(session, tenant_id)
            delivery = await session.scalar(
                select(EmailDelivery)
                .where(
                    EmailDelivery.tenant_id == tenant_id,
                    EmailDelivery.template_key == "password_reset",
                    EmailDelivery.recipient == email,
                )
                .order_by(EmailDelivery.created_at.desc())
                .limit(1)
            )
        if delivery is not None and delivery.encrypted_template_data:
            data = decrypt_template_data(delivery.encrypted_template_data, settings)
            return slug, parse_qs(urlparse(str(data["action_url"])).query)["token"][0]
    raise AssertionError("no reset email was queued")


@pytest.mark.asyncio
async def test_failed_sign_ins_are_throttled_per_address_across_accounts() -> None:
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    email = f"spray-{suffix}@example.com"
    await _provision(email, [f"spray-{suffix}"])
    attacker_ip = f"198.51.100.{int(suffix[:2], 16) % 250 + 1}"
    original_limit = settings.sign_in_failures_per_ip_limit
    settings.sign_in_failures_per_ip_limit = 3
    try:
        async with _client(attacker_ip) as attacker:
            # Like the other throttles, the failure after the limit starts the block.
            for index in range(4):
                failed = await attacker.post(
                    "/api/v1/auth/sign-in",
                    json={
                        "email": f"victim{index}-{suffix}@example.com",
                        "password": "Guess#123456",
                    },
                )
                assert failed.status_code == 401, failed.text
            # Even the right password is refused from that address now.
            blocked = await attacker.post(
                "/api/v1/auth/sign-in", json={"email": email, "password": PASSWORD}
            )
            assert blocked.status_code == 429, blocked.text
        # Other addresses are unaffected, and successful sign-ins never count.
        async with _client("203.0.113.77") as office:
            for _ in range(5):
                ok = await office.post(
                    "/api/v1/auth/sign-in", json={"email": email, "password": PASSWORD}
                )
                assert ok.status_code == 200, ok.text
    finally:
        settings.sign_in_failures_per_ip_limit = original_limit


@pytest.mark.asyncio
async def test_password_reset_ends_sessions_in_every_workspace_and_clears_the_lock() -> None:
    suffix = uuid.uuid4().hex[:8]
    email = f"reset-{suffix}@example.com"
    tenants = await _provision(email, [f"reset-a-{suffix}", f"reset-b-{suffix}"])

    sessions: dict[str, httpx.AsyncClient] = {}
    for slug in tenants:
        client = _client()
        signed_in = await client.post(
            f"/api/v1/t/{slug}/auth/sign-in", json={"email": email, "password": PASSWORD}
        )
        assert signed_in.status_code == 200, signed_in.text
        assert (await client.get(f"/api/v1/t/{slug}/auth/session")).status_code == 200
        sessions[slug] = client

    # Locked out at user level (what central sign-in checks) before the reset.
    first_tenant = next(iter(tenants.values()))
    async with session_factory() as session, session.begin():
        await apply_tenant_to_transaction(session, first_tenant)
        await session.execute(
            update(User)
            .where(User.email == email)
            .values(failed_sign_in_attempts=5, locked_until=datetime.now(UTC) + timedelta(hours=1))
        )

    try:
        async with _client() as anonymous:
            requested = await anonymous.post(
                "/api/v1/auth/password-reset/request", json={"email": email}
            )
            assert requested.status_code == 202, requested.text
            slug, token = await _reset_token(tenants, email)
            completed = await anonymous.post(
                f"/api/v1/t/{slug}/auth/password-reset/complete",
                json={"token": token, "new_password": NEW_PASSWORD},
            )
            assert completed.status_code == 200, completed.text

        for other_slug, client in sessions.items():
            gone = await client.get(f"/api/v1/t/{other_slug}/auth/session")
            assert gone.status_code == 401, f"{other_slug}: {gone.text}"

        async with _client() as fresh:
            signed_in = await fresh.post(
                "/api/v1/auth/sign-in", json={"email": email, "password": NEW_PASSWORD}
            )
            assert signed_in.status_code == 200, signed_in.text
    finally:
        for client in sessions.values():
            await client.aclose()


@pytest.mark.asyncio
async def test_money_fields_have_a_business_ceiling() -> None:
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    email = f"cap-{suffix}@example.com"
    slug = f"cap-{suffix}"
    await _provision(email, [slug])
    async with _client() as owner:
        await owner.post(
            f"/api/v1/t/{slug}/auth/sign-in", json={"email": email, "password": PASSWORD}
        )
        csrf = {"X-CSRF-Token": owner.cookies.get(settings.csrf_cookie_name) or ""}
        absurd = await owner.post(
            f"/api/v1/t/{slug}/ideas",
            json={"title": "Too good", "estimated_annual_saving": "99999999999999"},
            headers=csrf,
        )
        assert absurd.status_code == 422, absurd.text
        fine = await owner.post(
            f"/api/v1/t/{slug}/ideas",
            json={"title": "Plausible", "estimated_annual_saving": "2500000"},
            headers=csrf,
        )
        assert fine.status_code in (200, 201), fine.text
