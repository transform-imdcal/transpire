"""Wipe all TRANSPIRE data and start again with one fresh Workspace Owner.

What it does:
  1. Deletes every uploaded file the database knows about (local folder or S3 bucket).
  2. Empties every table (users, workspaces, ideas, projects, files, audit, email outbox,
     HR directory, SSO settings ...) but keeps the schema and the Alembic migration
     version, so the app code and migrations are untouched.
  3. Re-creates one workspace (default workflow, master data, idea bank policy, roles)
     and a new administrator as Workspace Owner + platform admin.

Local (from backend/):
  .venv/bin/python scripts/reset_development.py --email you@example.com --name "Your Name"

Production (on the server, with the app stopped):
  docker compose ... run --rm -it --no-deps backend python scripts/reset_development.py \\
      --production --email you@example.com --name "Your Name" \\
      --workspace-slug <slug> --workspace-name "<Workspace name>"

The password is asked interactively (min 12 chars), or read from --password-env VAR.
In production you must also type the database name to confirm. There is no undo:
take a database backup first.
"""

import argparse
import asyncio
import getpass
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--email", required=True, help="New administrator email")
    parser.add_argument("--name", required=True, help="New administrator display name")
    parser.add_argument("--workspace-slug", help="Workspace short name (default: DEV_TENANT_SLUG)")
    parser.add_argument(
        "--workspace-name", help="Workspace display name (default: DEV_TENANT_NAME)"
    )
    parser.add_argument("--password-env", help="Read the password from this environment variable")
    parser.add_argument("--keep-files", action="store_true", help="Do not delete uploaded files")
    parser.add_argument(
        "--production",
        action="store_true",
        help="Required when ENVIRONMENT=production. You will type the database name to confirm.",
    )
    parser.add_argument(
        "--yes", action="store_true", help="Skip confirmation (not allowed in production)"
    )
    return parser.parse_args()


def read_password(args: argparse.Namespace) -> str:
    if args.password_env:
        password = os.environ.get(args.password_env, "")
    else:
        password = getpass.getpass("New admin password (min 12 chars): ")
        if password != getpass.getpass("Repeat password: "):
            sys.exit("Passwords do not match.")
    if len(password) < 12:
        sys.exit("Password must contain at least 12 characters.")
    return password


def database_name(url: str) -> str:
    return url.rsplit("/", 1)[-1].split("?", 1)[0]


async def current_counts() -> dict[str, int]:
    from sqlalchemy import text

    from app.core.database import session_factory

    counts: dict[str, int] = {}
    async with session_factory() as session:
        for table in ("tenants", "users", "ideas", "projects", "stored_files"):
            result = await session.execute(text(f"SELECT count(*) FROM {table}"))
            counts[table] = result.scalar_one()
    return counts


async def stored_keys() -> list[str]:
    from sqlalchemy import text

    from app.core.database import session_factory

    async with session_factory() as session:
        rows = await session.execute(text("SELECT storage_key FROM stored_files"))
        return [row[0] for row in rows if row[0]]


async def delete_files(settings, keys: list[str]) -> None:
    from app.core.storage import get_storage

    if settings.storage_backend.casefold() == "local":
        root = Path(settings.storage_local_dir)
        if root.exists():
            for child in root.iterdir():
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()
        print(f"  Emptied local storage {root}")
        return
    if not keys:
        print("  No stored files to delete")
        return
    await get_storage(settings).delete(keys)
    print(f"  Deleted {len(keys)} objects from s3://{settings.storage_bucket}")


async def wipe_database() -> int:
    from sqlalchemy import text

    from app.core.database import session_factory

    async with session_factory() as session, session.begin():
        rows = await session.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
            )
        )
        tables = [row[0] for row in rows]
        if tables:
            joined = ", ".join(f'public."{name}"' for name in tables)
            await session.execute(text(f"TRUNCATE {joined} RESTART IDENTITY CASCADE"))
    return len(tables)


def main() -> None:
    args = parse_args()

    # Feed the new admin/workspace into the existing seed routine via its settings.
    os.environ["DEV_ADMIN_EMAIL"] = args.email.strip()
    os.environ["DEV_ADMIN_NAME"] = args.name.strip()
    if args.workspace_slug:
        os.environ["DEV_TENANT_SLUG"] = args.workspace_slug.strip()
    if args.workspace_name:
        os.environ["DEV_TENANT_NAME"] = args.workspace_name.strip()

    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    is_production = settings.environment.casefold() == "production"
    if is_production and not args.production:
        sys.exit("ENVIRONMENT=production: re-run with --production if you really mean it.")
    if is_production and args.yes:
        sys.exit("--yes is not allowed in production; confirm interactively.")
    if is_production and not (args.workspace_slug and args.workspace_name):
        sys.exit("In production pass --workspace-slug and --workspace-name explicitly.")

    os.environ["DEV_ADMIN_PASSWORD"] = read_password(args)
    get_settings.cache_clear()  # pick up the new admin values
    settings = get_settings()
    if str(settings.development_admin_email).casefold() != args.email.strip().casefold():
        sys.exit("Could not apply the new admin email; nothing was changed.")

    async def run() -> None:
        from seed_development import seed

        db_name = database_name(settings.database_url)
        counts = await current_counts()
        keys = [] if args.keep_files else await stored_keys()

        print()
        print("This will PERMANENTLY delete ALL data. There is no undo.")
        print(f"  environment : {settings.environment}")
        print(f"  database    : {str(settings.database_url).split('@')[-1]}")
        print("  currently   : " + ", ".join(f"{v} {k}" for k, v in counts.items()))
        if args.keep_files:
            print("  files       : kept")
        elif settings.storage_backend.casefold() == "local":
            print(f"  files       : local folder {settings.storage_local_dir}")
        else:
            print(f"  files       : {len(keys)} objects in s3://{settings.storage_bucket}")
        print(f"  new owner   : {args.email} ({args.name})")
        print(
            f"  workspace   : {settings.development_tenant_slug} "
            f"({settings.development_tenant_name})"
        )
        if is_production:
            answer = input(f"Type the database name '{db_name}' to continue: ").strip()
            if answer != db_name:
                sys.exit("Cancelled. Nothing was changed.")
        elif not args.yes:
            if input("Type WIPE to continue: ").strip() != "WIPE":
                sys.exit("Cancelled. Nothing was changed.")

        if not args.keep_files:
            await delete_files(settings, keys)
        count = await wipe_database()
        print(f"  Truncated {count} tables (schema + migrations kept)")
        await seed(allow_production=is_production)

    asyncio.run(run())
    print("Done. Restart the backend so old sessions and caches are dropped.")


if __name__ == "__main__":
    main()
