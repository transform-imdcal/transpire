# TRANSPIRE: Vulnerability Assessment & Penetration Test

**Date:** 15 Dec 2026  **Target:** `main` @ d2434b8 plus uncommitted working tree  **Type:** white-box (code review, dependency audit, live API testing)

## Summary

| Severity | Count |
|---|---|
| Critical | 0 (one critical dependency advisory, counted under High) |
| High | 2 |
| Medium | 10 |
| Low | 14 |
| Info | 7 |

The core controls are solid:
- Tenant isolation holds. Every query is filtered by tenant, and Postgres row-level security is enforced on top.
- Passwords use Argon2. Tokens are random and stored only as hashes, and each works once.
- CSRF protection, role guardrails, and the checks behind approval actions all work.
- No SQL injection, template injection, XSS or open redirect was found.

The most serious problems:
1. Users can sign in with a password to a workspace that requires Microsoft SSO. **Confirmed by live test.**
2. The Next.js version has critical security advisories.
3. Clients can spoof their IP address through the proxy headers, which weakens every IP-based throttle. **Confirmed by live test.**

### How it was tested
- **Code review:** four parallel reviews covering auth/session/tenancy, access control, files/SSRF/parsers, and email/frontend/infra.
- **Dependency audit:** `npm audit` for the frontend and `pip-audit` against `uv.lock`.
- **Live testing:** the FastAPI app was run in-process against a separate throwaway database (`transpire_vapt`) seeded with test users. Your development database was not touched.

### Not covered
- No network or TLS scan of the deployed QA or production host.
- The Next.js frontend was not run in a browser.
- LibreOffice and S3/GuardDuty were not exercised. The S3 findings come from the code only.

---

## High

> **Status (15 Dec 2026):**
> - **H1 is fixed.** `select_workspace` now re-checks SSO. The regression test `backend/tests/test_workspace_selection_sso_integration.py` fails on the old code and passes on the new.
> - **H2 is fixed.** Next.js and `eslint-config-next` are now 16.5.1. `npm audit fix` cleared the sharp and source-map-js advisories, and `npm audit` now reports 0 vulnerabilities.

### H1. Password sign-in can bypass mandatory SSO: **confirmed live**
`backend/app/domains/identity/controllers.py:518-523` (`select_workspace`)

**Problem:** `central_sign_in` correctly removes workspaces that require SSO before it issues a selection token. `select_workspace` then rebuilds the list from `list_active_user_workspaces` without that check. The token also does not record which workspaces it was issued for.

**Proof of concept** (run against the throwaway database):
1. Anita is a member of `transpire-local`, `vapt-c` and `vapt-sso`. `vapt-sso` is set to require SSO.
2. `POST /auth/sign-in` offers only `transpire-local` and `vapt-c`.
3. `POST /auth/select-workspace {tenant_id: <vapt-sso>}` returns **200 with a full session**.
4. `GET /t/vapt-sso/auth/session` returns **200**.

**Impact:**
- A user who has been disabled in Entra, or an attacker with an old or stolen password, can get into an SSO-only workspace.
- This bypasses MFA, conditional access and offboarding.
- It applies to anyone with two or more password workspaces, which typically means people who work across group companies and platform admins.

**Fix:**
- Store `allowed_tenant_ids` on `WorkspaceSelectionToken`, the same way `SSOWorkspaceSelectionToken` already does.
- Also re-check `tenant_requires_sso` inside `select_workspace`.

### H2. Next.js 16.3.1 has critical security advisories
`frontend/package.json` pins `"next": "16.3.1"`.

**Problem:** `npm audit` reports 19 advisories for this version. They include:
- unauthenticated remote code execution in the image optimization API (AVIF and SVG, GHSA-2xp9-vwfh-vxw4 and GHSA-2464-fhr4-w9xw);
- server-side request forgery in image optimization (GHSA-cjq9-62q9-8jv4);
- cache poisoning in self-hosted deployments.

**Exposure:** the app uses `next/image` in about 10 components, so the image optimizer is reachable.

**Fix:**
- Upgrade to `next@16.5.1` or later.
- Also run `npm audit fix` for `sharp` (High: libheif and librsvg) and `source-map-js` (High).

---

## Medium

> **Status (15 Dec 2026):**
> - **M1** belongs to the server team (nginx and Uvicorn proxy trust) and has been handed to them. The part the app can handle is done: password-reset requests now also have a limit per account that ignores IP.
> - **M2–M10 are fixed.** The **Fix** notes below describe the fix as recommended. Some fixes as built differ:
>
> | # | What changed |
> |---|---|
> | M2 | Failed sign-ins are now throttled per IP across all accounts: 50 per 15 minutes by default, set by `SIGN_IN_FAILURES_PER_IP_LIMIT`. Only failures count, so many people signing in from one office IP are not blocked. |
> | M3 | A password reset now ends the user's sessions in every workspace and also clears `users.locked_until`. |
> | M4 | Uploads now go to a staging key (`…/upload`). After the checks pass, the server writes exactly the bytes it checked to `…/original`. A browser can never write to the real key, so re-sending the form changes nothing. |
> | M5 | The recovery link is now stored only in the encrypted data. |
> | M6 | Benefits must now be reviewed by an admin who did not raise the idea, did not send the month to Finance, and is not on the project team. |
> | M7 | The bulk `PUT /projects/{id}/milestones` endpoint has been removed. |
> | M8 | Estimates now count on the leaderboard only once the idea is approved. Money fields are capped at 100,000,000,000 (₹10,000 crore). |
> | M9 | Upgraded: pillow 13.0.0, cryptography 50.0.2, asyncssh 2.24.2, dnspython 2.9.2, certifi 2026.11.20. pip-audit is now clean. |
> | M10 | Next.js now sends `frame-ancestors 'none'`, `base-uri`, `object-src` and `form-action` in its CSP, plus `X-Frame-Options`, `nosniff`, `Referrer-Policy` and `Permissions-Policy`. Script and style sources are **not** restricted yet: that needs per-request nonces. |

### M1. Clients can spoof their IP address through `X-Forwarded-For`: **confirmed**
Files: `deploy/docker-compose.prod.yml:55-56` (`--forwarded-allow-ips=*`) and `deploy/nginx/transpire.conf:54` (`$proxy_add_x_forwarded_for`).

**Problem:**
- nginx adds the real address to the end of whatever `X-Forwarded-For` the client sent.
- Uvicorn 0.53 trusts every hop when the setting is `*`, so it takes the left-most entry, which the client controls.
- Test: the header `X-Forwarded-For: 6.6.6.6, 203.0.113.5` made the app see the client as `6.6.6.6`.

**Impact:**
- Every IP-based throttle can be bypassed. An attacker can send unlimited password-reset emails to a victim.
- Anyone can lock out any account, because the account lockout is global: five bad passwords every 15 minutes.
- IP addresses in the audit and authentication logs can be forged.

**Fix:**
- In nginx, use `proxy_set_header X-Forwarded-For $remote_addr;`.
- Set `--forwarded-allow-ips` to the nginx or Docker gateway address only.
- Add a password-reset throttle per account that ignores IP.

### M2. Password spraying is not throttled: **confirmed live**
`identity/security.py:16`, `controllers.py:387`

**Problem:** the sign-in throttle key is `action:email:IP`. In testing, 14 failed sign-ins from one IP against 14 different emails all returned 401 and none were throttled.

**Impact:** combined with M1, nothing limits one attacker from trying a common password across every account.

**Fix:** add a throttle keyed on IP alone, for example 30 attempts per 15 minutes, plus a global anomaly alert.

### M3. Password reset signs the user out of only one workspace
`identity/controllers.py:873-882`, `repositories.py:261-276`

**Problem:**
- The password hash is shared across all of a user's workspaces.
- `revoke_user_sessions` only revokes sessions in the workspace named in the reset link.
- A reset also clears `membership.locked_until`, but not `users.locked_until`, which is the lock central sign-in actually checks.

**Impact:** an attacker's 30-day "remember me" session in another workspace survives the victim's password reset.

**Fix:**
- Revoke the user's sessions in all workspaces. Because of row-level security, this needs a `SECURITY DEFINER` function.
- Clear `users.locked_until` on reset.

### M4. An attachment can be replaced after it passes checks
`files/controllers.py:432-437`, `:656-706`, `core/storage.py:178-195`

**Problem:**
- The presigned S3 POST form is valid for 300 s by default, and up to 3600 s.
- `/complete` checks the file once: magic bytes, no macros, and a SHA-256 hash.
- Later downloads and page renders read whatever object is at that key at the time. Nothing ties them to the version that was checked.

**Impact:** a Contributor can upload a clean `.xlsx`, mark it complete, then re-send the same form with a macro or malicious workbook. Approvers would download it believing it was checked.

**Fix (pick one):**
- Upload to a staging key, then copy to the final key on the server after the checks pass.
- Or record the `VersionId`/`ETag` of the checked object and require it on every GET.
- In either case, shorten the form lifetime to about 60 s.

### M5. The SSO recovery token is stored unencrypted in the email outbox
`identity/sso.py:980-982`

**Problem:** the raw `?token=` link is written to the unencrypted `template_data` column, in addition to the encrypted field. Invitation and reset links correctly use only the encrypted field.

**Impact:** anyone who can read the database or a backup within 15 minutes can use the token for break-glass recovery of SSO.

**Fix:**
- Remove `action_url` from `template_data`.
- Consider clearing the encrypted data once the email is sent.

### M6. A Workspace Admin can validate benefits on their own project
`projects/controllers.py:1451-1470`

**Problem:** the only check is `is_workspace_admin`. It does not compare the reviewer with the person who submitted the figures or with the project team.

**Impact:** an Admin can enter actuals, submit them and validate them alone. The figures then feed the dashboard value and the leaderboard.

**Fix:**
- Block the reviewer if they are the submitter, on the team, or the idea owner.
- Ideally, add a dedicated Finance permission.

### M7. The old bulk `PUT /projects/{id}/milestones` endpoint bypasses baseline controls
`projects/views.py:102`, `projects/controllers.py:636-760`

**Problem:**
- The endpoint deletes all milestones and re-inserts them from the client's data, with ids chosen by the client.
- It drops `baseline_*` and skips the mandatory reason for re-planning.
- It skips the `CHARTER_IN_PROGRESS` block and writes only one generic audit event.
- The frontend no longer uses it.

**Impact:** any project team member can silently wipe the baseline and variance history.

**Fix:** remove the endpoint.

### M8. The leaderboard ranks unapproved, unlimited, self-declared estimates
`ideas/leaderboard.py:35-41`, `:186-187`; `ideas/schemas.py:38-39` (`ge=0` only)

**Impact:** a Contributor can submit `estimated_annual_saving: 99999999999999` and go straight to the top. They stay there even after the idea is sent back for correction. Values above the `Numeric(16,2)` limit also cause a 500 error.

**Fix:**
- Count only approved ideas or validated savings.
- Add a business limit with `le=` on the money fields.

### M9. Vulnerable Python dependencies
From `pip-audit` against `uv.lock`:

| Package | Version | Advisories | Fixed in | Why it matters here |
|---|---|---|---|---|
| pillow | 12.3.0 | 42 | 13.0.0 | Decodes uploaded images and photos (`files/render.py`) |
| cryptography | 46.0.7 | 7 | 48.0.1+ | Fernet outbox, SSO |
| asyncssh | 2.23.1 | 1 | 2.24.0 | SFTP client |
| dnspython | 2.8.0 | 2 | 2.9.2 | |
| certifi | 2026.7.22 | 2 | 2026.10.18 | |

**Fix:** `uv lock --upgrade-package pillow --upgrade-package cryptography --upgrade-package asyncssh --upgrade-package dnspython --upgrade-package certifi`, then re-run the tests. Pillow 13 is a major-version upgrade.

### M10. The frontend sends no CSP and has no protection against being framed
`frontend/next.config.ts` has no `headers()`. nginx adds only HSTS. `X-Frame-Options` is sent only on `/api` responses.

**Impact:** another site can load the approve or reclassify screens in a hidden frame and trick users into clicking (clickjacking).

**Fix:** add `Content-Security-Policy` (including `frame-ancestors 'none'`), `X-Frame-Options: DENY`, `nosniff` and `Referrer-Policy`. Set them in `next.config.ts` or in nginx.

---

## Low

| # | Finding | Location | Fix |
|---|---|---|---|
| L1 | SSO login CSRF: the OIDC `state` is not tied to the browser that started sign-in, so an attacker can sign a victim into the attacker's account | `sso.py:119-149`, `sso_views.py:109-146` | Set a short-lived HttpOnly cookie with a random value when sign-in starts, and check it on the callback |
| L2 | Turning SSO on does not revoke existing password sessions, including 30-day ones | `sso.py:870-925` | Revoke all `auth_sessions` for the workspace when SSO is activated |
| L3 | An approver can delegate to the next level's approver; auto-skip then merges two approvals into one person | `delegation.py:66-86`, `approval_routing.py:325` | Exclude assignees of any level in the current round |
| L4 | Review-edit rights continue after a reviewer delegates, or after their task is cancelled or superseded | `approval_routing.py:160-168` | Allow only active tasks in the latest round |
| L5 | An Admin can reverse decisions on their own idea | `approval_actions.py:200` | Forbid reversal when the Admin is the submitter |
| L6 | GuardDuty malware scanning is off by default, so `.xlsx` originals reach the whole workspace unscanned | `config.py:173`, `transpire.env.example:86` | Require it in production |
| L7 | LibreOffice conversion has no memory limit and a weak timeout kill, and runs as root with network access. Latent: LibreOffice is not in the current image | `files/controllers.py:527-569` | `os.killpg`, `RLIMIT_AS`, a sandbox with no network, a semaphore |
| L8 | The SFTP SSRF guard allows `100.64.0.0/10`, and an allow-list entry overrides the loopback and metadata blocks | `directory/sftp.py:62-79` | Require `is_global`; always block loopback, link-local and metadata |
| L9 | Every page view starts a render process, with no rate limit or cache, so it can be used for denial of service | `files/views.py:170-212` | Cache renders and add a semaphore and per-user limit |
| L10 | Lists with no paging (`/ideas`, `/projects`, `/projects/charters`, `/projects/team-candidates`, which shows emails even to Viewers); the HR upload reads the whole body before checking size | various | Add pagination and stream the upload with a size cap |
| L11 | The backend container runs as root | `backend/Dockerfile` | Add `USER app` |
| L12 | The production validator does not reject `DEBUG=true` | `config.py:228-241` | Add the check |
| L13 | nginx: HSTS is dropped on `/_next/static/` (because a location-level `add_header` replaces the server-level ones); `server_tokens` is on; HSTS lacks `includeSubDomains` | `transpire.conf:40,70` | Repeat HSTS in that location; `server_tokens off` |
| L14 | GitHub Actions are pinned by tag, not commit SHA, in the deploy job, which can run commands on EC2 as root | `.github/workflows/*.yml` | Pin each action to a full SHA |

## Informational
- `/docs` and `/openapi.json` are served by the app. nginx does not route them in the reference config. Disable them in production anyway (`docs_url=None, openapi_url=None`).
- The dev `docker-compose.yml` exposes Postgres on `0.0.0.0:5432` with the default `change-me` password. Production does not use this file.
- SSO links an account on first sign-in by matching `preferred_username` or `email`, which Microsoft says can change. Prefer `oid`.
- `project_status` is returned to anyone who can see the idea in the Idea Bank (`ideas/controllers.py:798`). It should be gated like `project_id`.
- The SFTP test and check-key actions accept any port and show raw errors, so admins can use them to probe ports.
- The CSRF exemption uses `endswith` matching. It is not exploitable today, but exact matching is safer. The unused tenant-level `sign_in()` (`controllers.py:177`) has no SSO check and should be deleted.
- SFTP credentials share the outbox Fernet key and are not tied to their workspace.

## Checked and found sound
- **Tenancy:** set by the path only, with TrustedHost enabled. Sessions are tied to one tenant (a cross-tenant cookie gets 401, tested). Row-level security is enforced.
- **Roles:** Admins cannot change their own role or promote anyone to Owner. They cannot demote or deactivate an Owner. Viewers and Contributors get 403 on all admin and platform routes. All of this was tested.
- **CSRF:** a request with no header gets 403 (tested). Logout invalidates the session (tested).
- **Error responses:** sign-in failures and reset requests return identical responses, so they do not reveal which accounts exist.
- **Credentials and tokens:** Argon2 with a dummy hash for unknown users; 48-byte tokens stored as hashes and used once.
- **OIDC:** PKCE, nonce, and checks on the JWKS signature, issuer, `tid` and audience.
- **Approvals:** actions require the caller to be the assignee and the task to be pending, with `FOR UPDATE`. Submitters are excluded from approving their own ideas.
- **Files:** object keys are generated on the server, and the S3 form fixes key, type, size and KMS. Originals are never shown inline. Subprocesses take argument lists, never a shell.
- **Email templates:** Jinja autoescape, with no `|safe`. Admin wording uses a regex replacement, not template code, so there is no SSTI. Previews are sandboxed.
- **Secrets:** no secrets in git history. The IAM policies are narrowly scoped.

## Fix first
1. **H1:** add the SSO check to `select_workspace`. It is a small change.
2. **H2:** upgrade Next.js to 16.5.1 or later.
3. **M1 and M2:** fix nginx and Uvicorn trust of `X-Forwarded-For`, and add a throttle keyed on IP alone.
4. **M3 and M5:** revoke sessions in all workspaces on password reset, and remove the plaintext recovery link.
5. **M4 and M9:** stop attachment replacement and upgrade Pillow.
