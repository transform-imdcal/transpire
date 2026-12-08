# Resetting TRANSPIRE to a clean slate (production)

This **empties** the TRANSPIRE database and starts it again with one workspace and one new
Workspace Owner. The database, its tables, its login and the migration history all stay;
only the rows are removed. Uploaded files listed in the database are deleted from the S3 bucket.

Run it only when the application owner has asked for it in writing. **It cannot be undone
except by restoring the backup in step 2.**

## What you need from the application owner

| Item | Example |
| --- | --- |
| New administrator email | `name@your-company.com` |
| New administrator full name | `First Last` |
| Workspace short name (the `<slug>` in `https://<domain>/t/<slug>/...`) | `dishman` |
| Workspace display name | `Dishman Group` |

You type a **temporary password** for the new administrator. Share it with them by a private
channel; they change it straight away with **Forgot password** on the sign-in page.

## Steps

All commands run on the TRANSPIRE EC2 host. Connect with **AWS Systems Manager → Session
Manager → Start session** (or SSH if your team uses it). The reset asks questions, so use an
interactive session, not *Run Command*.

### 1. Go to the app folder and check the script is there

```bash
sudo su - ubuntu
```

```bash
cd /opt/transpire && ls backend/scripts/reset_development.py
```

If the file is missing, the release that contains it has not been deployed yet. Stop and ask
the application owner.

Set a shortcut for the Compose command (paste as is):

```bash
DC="docker compose --project-name transpire --project-directory deploy --env-file .env -f deploy/docker-compose.prod.yml"; docker network inspect webproxy >/dev/null 2>&1 && DC="$DC -f deploy/docker-compose.webproxy.yml"; echo "$DC"
```

### 2. Back up the database

Find the database name: it is the last part of `DATABASE_URL` in `.env`.

```bash
grep '^DATABASE_URL=' .env | sed 's#.*/##'
```

Take the backup (replace `<db_name>`), then confirm the file is not empty:

```bash
sudo mkdir -p /var/backups/transpire && sudo chown postgres:postgres /var/backups/transpire
```

```bash
sudo -u postgres pg_dump -Fc <db_name> > /var/backups/transpire/before-reset-$(date +%F-%H%M).dump
```

```bash
ls -lh /var/backups/transpire/
```

If PostgreSQL is on a separate server, take the backup there (or ask the DBA) before going on.

### 3. Stop the backend and email worker

```bash
$DC stop backend email-worker
```

The site shows an error page until step 5. That is expected.

### 4. Run the reset

Replace the four values in angle brackets:

```bash
$DC run --rm -it --no-deps backend python scripts/reset_development.py --production --email <admin-email> --name "<Admin Name>" --workspace-slug <slug> --workspace-name "<Workspace Name>"
```

It will:

1. ask for the temporary password twice (at least 12 characters; nothing is shown as you type);
2. print what it is about to empty: database, current counts, number of S3 files, new owner, workspace;
3. ask you to **type the database name**. Anything else cancels with nothing changed.

A successful run ends with:

```
Administrator email: <admin-email>
Done. Restart the backend so old sessions and caches are dropped.
```

### 5. Start the app again

```bash
$DC up -d backend email-worker
```

```bash
$DC ps
```

Both should show `running` / `healthy` within a minute.

### 6. Hand over

Send the application owner the sign-in link `https://<domain>/t/<slug>/sign-in`, then the
temporary password separately. Ask them to change it with **Forgot password**.

## If something goes wrong

- **Cancelled or failed before "Truncated ... tables"**: nothing in the database changed. Fix the cause and run step 4 again.
- **Failed after that point**: run step 4 again; it is safe to repeat.
- **Need the old data back**: restore the backup from step 2 (stop the app first):

  ```bash
  sudo -u postgres pg_restore --clean --if-exists -d <db_name> /var/backups/transpire/<file>.dump
  ```

  Files already deleted from S3 come back only if the bucket has versioning enabled.

## After the reset (application owner)

Microsoft sign-in (SSO), the HR SFTP connection, approver groups and email templates are
stored in the database, so they must be set up again in the admin screens. Everyone else has
to be invited again or arrive through the HR directory sync.
