"""Scheduled jobs for every active workspace. Run from cron, e.g. every 15 minutes:

    */15 * * * * cd /srv/transpire/backend && .venv/bin/python scripts/run_scheduled_jobs.py

For each workspace it: fetches each HR source's report from its SFTP server (at most once
per --fetch-every-hours), applies any file dropped into a source's inbox folder, deletes
processed HR files older than the source's retention period, creates the Sites and
Departments HR names and refreshes HR-linked profiles, sends overdue approval
reminders, runs the Notifications centre's rules (updates and digests), and clears uploads that were never finished. Every step is idempotent, so overlapping or repeated runs
are harmless; a failure in one workspace never stops the others.
"""

import argparse
import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text

from app.core.config import get_settings
from app.core.database import session_factory
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.directory.models import DirectorySource
from app.domains.directory.org_sync import refresh_hr_profiles
from app.domains.directory.sftp_controllers import fetch_and_apply
from app.domains.directory.sync import process_inbox, purge_old_copies
from app.domains.files.controllers import purge_abandoned_uploads
from app.domains.ideas.approval_reminders import send_overdue_reminders
from app.domains.ideas.notification_rules import run_notification_rules


async def _sources_due(tenant_id, every: timedelta) -> list:
    """Sources whose SFTP fetch is switched on, trusted, and not run within ``every``."""
    async with session_factory() as session, session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        sources = (
            await session.scalars(
                select(DirectorySource).where(
                    DirectorySource.tenant_id == tenant_id,
                    DirectorySource.enabled.is_(True),
                    DirectorySource.trusted_host_key.is_not(None),
                )
            )
        ).all()
        cutoff = datetime.now(UTC) - every
        return [
            (source.id, source.name)
            for source in sources
            if source.last_run_at is None or source.last_run_at <= cutoff
        ]


async def run(only: str | None, fetch_every: timedelta, skip_sftp: bool) -> int:
    settings = get_settings()
    async with session_factory() as session:
        tenants = (
            (await session.execute(text("SELECT * FROM list_platform_tenants()"))).mappings().all()
        )
    failures = 0
    for tenant in tenants:
        slug, tenant_id = tenant["slug"], tenant["tenant_id"]
        if tenant["status"] != "active" or (only and slug != only):
            continue
        try:
            for source_id, source_name in (
                [] if skip_sftp else await _sources_due(tenant_id, fetch_every)
            ):
                async with session_factory() as session:
                    result = await fetch_and_apply(
                        tenant_id=tenant_id,
                        tenant_slug=slug,
                        actor=None,
                        settings=settings,
                        session=session,
                        source_id=source_id,
                    )
                status = "ok" if result.ok else "FAILED"
                print(f"{slug}: SFTP {source_name} {status}: {result.message}")
                failures += 0 if result.ok else 1
            async with session_factory() as session:
                for run_ in await process_inbox(
                    tenant_id=tenant_id,
                    tenant_slug=slug,
                    actor=None,
                    settings=settings,
                    session=session,
                ):
                    print(f"{slug}: inbox {run_.file_name} -> {run_.status}")
            async with session_factory() as session:
                org = await refresh_hr_profiles(tenant_id, session)
            if any(
                org[key]
                for key in (
                    "sites_added",
                    "departments_added",
                    "profiles_updated",
                    "records_filled",
                )
            ):
                print(f"{slug}: HR directory refresh {org}")
            async with session_factory() as session:
                removed = await purge_old_copies(
                    tenant_id=tenant_id, tenant_slug=slug, settings=settings, session=session
                )
            if removed:
                print(f"{slug}: removed {removed} old HR file copy(ies)")
            async with session_factory() as session:
                sent = await send_overdue_reminders(tenant_id, settings, session)
            if sent.reminded or sent.escalated:
                print(f"{slug}: {sent.reminded} reminder(s), {sent.escalated} escalation(s)")
            async with session_factory() as session:
                rules = await run_notification_rules(tenant_id, settings, session)
            if rules.updates or rules.digests:
                print(f"{slug}: {rules.updates} rule update(s), {rules.digests} digest(s)")
            async with session_factory() as session:
                purged = await purge_abandoned_uploads(tenant_id, settings, session)
            if purged:
                print(f"{slug}: removed {purged} abandoned upload(s)")
        except Exception as error:  # noqa: BLE001 - one workspace must never block the rest
            failures += 1
            print(f"{slug}: FAILED {type(error).__name__}: {error}")
    return failures


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--tenant", help="Only this workspace shortname")
    parser.add_argument("--fetch-every-hours", type=float, default=24.0)
    parser.add_argument("--skip-sftp", action="store_true")
    args = parser.parse_args()
    failures = asyncio.run(
        run(args.tenant, timedelta(hours=args.fetch_every_hours), args.skip_sftp)
    )
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()
