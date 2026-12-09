# HR directory — multiple sources (subsidiaries)

Last updated: 2026-12-08 (built; this file now describes what shipped)

## Why

Employees report across group companies. A row in the parent HR file can name an RM or HoD who
works at a subsidiary, e.g.

```
100001 · Name · … · Dept · DU1019 (RM) · Name · 17583982 (HoD) · Name
```

DU1019 is never a row in the parent file: GDPR keeps the subsidiary's HR data out of it. The
subsidiary sends its own file over a **second SFTP**, and its structure can change for compliance
reasons. It may be as thin as:

```
DU1019 · Name · Email        or        DU1019 · Email
```

Subsidiary people are full users: they can be **Contributors** (submit ideas) and approvers.

Today the directory assumes exactly one file per workspace. Adding a second file as-is would break
things: `_plan` in `backend/app/domains/directory/sync.py` marks every stored employee who is not
in *this* file as missing, so each file would push the other file's people toward "left".

## Decisions already made (don't re-ask)

- **Employee IDs are unique across the whole group.** Formats differ (numeric `100001`,
  `17583982`; alphanumeric `DU1019`). One global key, no per-source prefixes.
- **Emails are never reused, and a rehire keeps their old ID** (company rule). Automated linking
  by email stays. Only manual activation gets a guard (§9).
- **Subsidiary people can be Contributors as well as approvers.** There is no approver-only source.
- **Dynamic RM/HoD step is skipped** when the person cannot be found, or when the submitter *is*
  that RM/HoD. No per-source fallback approver.
- A subsidiary file may contain only ID + email.
- Admins can edit **only the department** of a person's profile, picked from the departments
  their own source's HR file contains, with no custom values. Only when that source's file has no
  departments at all may admins add that source's department list themselves (§7).
- **HR wins over an admin's department edit:** when a later file brings a different department
  for that person, the edit is cleared (§7).

## 1. Sources

A workspace has one or more **directory sources**. Each source is a roster that owns the employee
rows it delivers.

New table `directory_sources` (replaces the one-per-workspace `directory_sftp_sources`):

| Column | Notes |
|---|---|
| `name` | Shown in the UI and used as the person's **organisation** (§6), e.g. "Dishman", "DU subsidiary" |
| `is_primary` | Exactly one per workspace; wins on email conflicts (§5) |
| `enabled` | Disabled sources are not fetched; their rows stay as they are |
| SFTP fields | Moved from `directory_sftp_sources` as-is: host, port, username, auth method, encrypted secret, remote path, trusted/presented host key, last run/status/message |
| `column_mapping` | JSONB, canonical field → header in the file (§3) |
| `header_fingerprint` | SHA-256 of the normalised, sorted headers the mapping was saved against |
| `allowed_email_domains` | Moved from tenant settings into each source |
| `max_drop_percent` | Moved from tenant settings into each source |
| `retention_days` | How long processed/rejected copies are kept on disk (default 90) |

`directory_employees` gains `source_id` (FK, not null). `directory_runs` gains `source_id`.
The unique key stays `(tenant_id, employee_id)`.

Inbox folders become per source: `<HR_DIRECTORY_INBOX_DIR>/<tenant-slug>/<source-slug>/`.

**Migration:** every workspace gets one primary source named after the workspace. It takes the
existing SFTP settings, allowed domains, drop percent, and a column mapping equal to today's
`HEADER_ALIASES`. All existing employees and runs point at it. The existing inbox folder is
treated as the primary source's folder, so nothing moves on disk.

## 2. IDs

`clean_id` normalises every ID the same way, in every column (employee, RM, HoD):

- trim and collapse spaces;
- numeric cells like `17583982.0` become `17583982` (already done);
- **uppercase**, so `du1019` and `DU1019` match.

If an ID column holds a numeric Excel cell, add a warning to the run report: leading zeros may
already have been lost in the export and cannot be recovered.

An ID that arrives in a second source while it already belongs to another source is **rejected
for that row** and listed under "Needs review": "DU1019 is already in Dishman".

## 3. Column mapping and structure changes

The parser keeps its canonical fields. A source's mapping says which header feeds each field.

| Field | Required |
|---|---|
| `employee_id` | yes |
| `email` | yes |
| `first_name`, `middle_name`, `last_name` | no |
| `location`, `department`, `sub_department` | no |
| `manager_employee_id`, `manager_name` | no |
| `hod_employee_id`, `hod_name` | no |

`manager_name` and `hod_name` are new. They are read only as a fallback name for the
referenced person (§4).

**Setting it up:** the admin uploads a sample file. TRANSPIRE suggests a mapping using today's
aliases. The admin confirms or changes it, and saving stores the mapping and the header
fingerprint. If no mapping was saved, the first file that applies pins the suggested mapping and
its fingerprint automatically.

**When a later file's headers differ from the fingerprint,** the run is `rejected` with
"The columns in this file changed. Review the mapping for <source>." Nothing is guessed and
nothing is applied. After the admin re-saves the mapping, the next file goes through.

Columns that are not mapped are dropped while parsing and never stored.

## 4. Names

A person's display name comes from the first of these that exists:

1. the name columns in their own row;
2. the `manager_name` / `hod_name` next to their ID in any other row of any source;
3. the part of their email before the `@`.

Never blank.

## 5. Sync per source

`run_directory_sync` takes a `source_id`, and everything in it is scoped to that source:

- **Plan:** "existing" means this source's rows only. A parent file never marks subsidiary
  people as missing, and the reverse also holds.
- **Missing and left:** an employee is missing or left only by absence from their own source's
  files, still 2 consecutive files (`LEAVE_AFTER_MISSING_RUNS`).
- **Drop guard, duplicate file, older file:** all compared within the same source.
- **Allowed domains:** the source's own list.
- **Email conflict across sources:** if the same email is on rows in two sources, the primary
  source's row keeps it. The other row's email is cleared and listed under "Needs review".
- **After every run** (any source): re-route open approvals (as today) and rebuild the
  **unresolved references** list (§10).

The scheduled job (`scripts/run_scheduled_jobs.py`) fetches every enabled source that is due,
and processes each source's inbox folder.

Processed and rejected copies older than `retention_days` are deleted by the scheduled job.

## 6. Organisation

Thin rows have no department or location. Each employee gets an **organisation**, taken from
their source's name. It is shown, with a filter, in People and the HR directory list. Reports and
leaderboards do not group by the HR department today, so they are unchanged.

## 7. Admin edits to department

A Workspace Admin or Workspace Owner can change **one** profile field: **department**. Everything
else on the profile (name, email, location, sub-department, RM, HoD) stays read-only and comes
from HR.

**Choices** depend on whether the person's own source has departments:

- **The source's HR file has departments:** the dropdown is the distinct, non-empty
  `department` values among the **active rows of that source**, sorted. There are no custom values.
- **The source's HR file has no departments** (no department column mapped, or the column is
  always empty): admins maintain that source's department list themselves on the source's
  settings (add, rename, remove). The dropdown offers that list. Values are trimmed, and
  duplicates that differ only in case are refused.

Either way there is no free text in the profile itself. The API rejects any value that is not in
the person's source's current list at save time.

Admin-added lists are stored in a new table `directory_source_departments` (source_id, name,
created_by, created_at), unique on `(source_id, lower(name))`.

**When a source starts sending departments:** as soon as any active row of the source has a
department, the HR values become the list and the admin-added list is no longer offered (it is
kept, read-only, in case the HR column goes away again). People whose edited department is not
among the HR values are listed under "Needs review", the same as below.

**Removing an admin-added department** that people still have is refused until they are moved
to another department or their edit is cleared.

**Storage:** a new column `department_override` on `directory_employees` (with
`department_override_by` and `department_override_at`). The HR value in `department` is never
overwritten, so the row hash and change detection stay clean. The **effective department** is
`department_override` if set, otherwise `department`. Everything that shows or groups by
department uses the effective value: People, the HR directory and `hr_profiles_by_user`.

**When HR changes the department:** if a later file brings a department for that person that
differs from the HR value at the time of the override, the override is **cleared** (HR wins
again). The run report lists it under "Department edits replaced by HR". If HR keeps sending the
same value, the override stays.

**When the chosen department disappears:** if no active row in the source has that department
any more, the override stays. The person is listed under "Needs review" until an admin picks
again.

**Sub-department:** when the department is overridden, the HR sub-department is hidden, because
it belongs to the old department.

**Who and what is recorded:** an audit event `directory.department_changed` (from, to, by). An
admin can clear an override to go back to the HR value. Accounts with no directory record
(created by hand) have no source, so their department cannot be edited.

API: `PUT /directory/employees/{employee_id}/department` with `{ "department": "<value>" | null }`.
`GET /directory/employees/{employee_id}/departments` returns that person's choices (used by the
editor in People and the HR directory).
`GET /directory/sources/{source_id}/departments` returns the choices and whether they come from
HR or from the admin-added list. `POST` / `PATCH` / `DELETE` on the same path manage the
admin-added list and are refused while the source sends departments.

## 8. Approval routing

Dynamic steps (`source == "dynamic"` in `approval_routing.py`):

- `_resolve_dynamic` looks the RM/HoD ID up across **all** sources (it already ignores the
  source, since the key is global).
- The step is **skipped** when:
  - the submitter has no RM/HoD in their row (e.g. a thin subsidiary row);
  - the referenced ID is in no source;
  - the referenced person has left, has no account, or cannot approve;
  - the submitter is that RM/HoD.
- For dynamic steps, `on_unresolved` is ignored and the step is always skipped. In the builder
  (`frontend/app/admin/approval-workflow/step-inspector.tsx`), the "if no one is found" choice is
  hidden for dynamic steps. Fixed group and person steps keep it.
- The skip reason (the routing note, e.g. "Reporting manager: HR ID DU1019 is not in any HR
  source") appears on the idea's approval timeline.

**Builder guard:** a workflow cannot be published without at least one fixed (group or person)
step. Otherwise an idea whose dynamic steps all skip would complete approval with no one
reviewing it.

## 9. Manual activation guard

In `verify_employees` (`backend/app/domains/directory/controllers.py`) and
`change_membership_status` (`backend/app/domains/tenants/controllers.py`, when reactivating):

Refuse to link or reactivate an account if:

- its `employee_number` is set and differs from the directory record's ID, or
- another directory record already points to that `user_id`.

Show the reason, e.g. "This account belongs to employee 100001."

Add a unique index on `memberships (tenant_id, employee_number)` where `employee_number` is not
null.

## 10. Unresolved references

After each run, list every RM/HoD ID that rows point to but that no source contains, with how
many employees reference it, e.g. "DU1019 — RM of 4 employees — not in any source". This shows
on the HR directory page.

It is information only, because the steps skip. It is how admins notice a missing subsidiary
row or a typo (`DU1019` vs `DU1901`) before people wonder why their RM never approved.

## 11. Admin UI (`frontend/app/admin/hr-directory/`)

- **Sources list:** name, primary flag, enabled, last run, status, employee count. Add a source
  or set a different one as primary. Making a source primary only moves the flag; each source
  keeps its slug and inbox folder.
- **Per source:**
  - SFTP card: today's `sftp-card.tsx`, scoped to the source.
  - Column mapping: upload a sample file, map the columns, save.
  - Allowed domains, drop percent, retention.
  - Departments: the HR list (read-only), or the admin-added list when the file has none.
  - Upload, Check inbox, Fetch now.
- **Employees list:** new "Organisation" column and filter. An admin can change a department
  from the person's row (People too), with a marker when it differs from HR.
- **Runs list:** a source column.
- **Unresolved references** panel.

API: today's `/directory/sftp*`, `/runs`, `/employees`, `/upload` and `/inbox/process` routes stay
where they are and take an optional `?source_id=` (default: the primary). `/directory/settings` is
gone; its fields live on the source. Source routes:

- `POST /directory/sources`, `PUT /directory/sources/{id}`, `DELETE /directory/sources/{id}`
  (not the primary, not while it has employees), `POST /directory/sources/{id}/primary`
- `POST /directory/sources/{id}/mapping/preview?file_name=` (raw file body),
  `PUT /directory/sources/{id}/mapping`
- `GET` / `POST` / `PATCH` / `DELETE ?name=` on `/directory/sources/{id}/departments`

SFTP settings, host-key check and trust stay Workspace Owner only; everything else is Workspace
Admin.

## 12. Tests

- Two sources: applying the parent file never marks subsidiary rows missing, and the reverse.
- Leavers counted only within their own source.
- An ID already owned by another source is rejected for that row.
- An email on rows in two sources stays with the primary source's row.
- Header change: the file is rejected, and nothing is applied.
- The name fallback chain.
- Department edit: only the source's values are accepted; admin-added list allowed only when the
  source has no departments and switches off once HR sends some; HR change clears the override;
  same HR value keeps it; the effective department shows everywhere.
- `du1019` matches `DU1019`.
- Dynamic step skipped for each skip reason, including when `on_unresolved` is set to fallback.
  The workflow builder no longer offers a fallback for RM/HoD steps.
- A workflow with only dynamic steps cannot be published.
- The manual activation guard in both entry points.
- Migration: existing data ends up in one primary source with an unchanged sync result.

## Not in this work

- Pseudonymised or hashed IDs/emails from a subsidiary (we need a real work email to invite).
- Any per-source approval workflow. All sources use the workspace's workflow.
- Fetching from anything other than SFTP or the inbox folder.

## Open questions

- Do subsidiary people wait for an admin to verify them, as everyone does today, or should a
  subsidiary's approvers be invited as soon as someone references them? The spec assumes the same
  verification flow as today (the sync invites no one).
- Is there a reporting need to restrict who sees which organisation's ideas? The spec assumes no:
  visibility rules stay as they are.
