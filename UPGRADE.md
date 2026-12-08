> **Portal v5** — See [DEPLOY-PORTAL.md](DEPLOY-PORTAL.md) for the current permissions and deployment procedure. Earlier admin-only editing instructions below are superseded.

> **Historical migration notes** — [AUTH.md](AUTH.md) supersedes the access rules, setup and testing instructions below. Public registration now creates a restricted account. Only admins edit journals.

# Weekbook: interns and mentors

The current application has **intern accounts and anonymous mentor visitors**, plus an administrator account-management panel and no public registration. The original cream background, dark-green cards, lime accents, serif heading, weekly archive, and mobile-responsive layout are retained.

## How it works

- The home page lists active interns by name, designation and department. A mentor opens an intern's Weekbook to view published progress without signing in.
- Each intern receives a unique user ID and password from the operator. Signing in opens that intern's own Weekbook.
- Interns can add, edit, delete, import and export only their own weeks. Each intern has a separate set of week numbers, so multiple interns can have Week 1.
- Draft weeks are visible only to their owner. Interns viewing another intern's Weekbook have the same read-only view as mentors.
- User IDs, email addresses, contact numbers, passwords and private drafts are excluded from the public directory. The signed-in intern can see their own private profile.
- Feedback remains private to the operator and is not exposed through any browser listing endpoint. The operator can read feedback and audit records through private commands.
- Administrators create, edit, activate/deactivate, reset passwords and delete intern accounts through the authenticated Admin Panel. Only explicit administrator accounts can use these APIs; former legacy roles do not automatically grant these privileges. No public signup page exists. Administrator privileges do not bypass ownership checks for weekly progress.

## Administrator panel

Open `https://YOUR-HOST/#admin-login` and sign in with the administrator user ID and password. The Admin Panel offers:

- Create intern: enter the name and user ID, or generate an ID; enter a password of at least 12 characters or generate one. The newly set password is shown once after saving so it can be shared privately. Existing passwords are never retrievable.
- Edit: update name, user ID, designation, department, picture URL, email and contact number. Leave the password blank to retain it, or enter/generate a new one. Saving revokes that intern's current sessions.
- Active: deactivate to hide the public Weekbook and stop login while preserving records; reactivate to restore access.
- Delete: requires typing the exact user ID and explicitly removes the intern account, its sessions and its live weekly records. Prefer deactivation to retain history. Existing backups and legacy migration snapshots are not erased by this action.
- Preserved Weekbook: if an unassigned legacy archive exists, create the correct intern's account, choose it, and confirm Link existing records. The destination must be empty; the operation never replaces existing progress.

The panel cannot edit or delete administrator accounts. Administrators are provisioned through the private command `python app.py create-admin --user-id YOUR-ADMIN-ID --name "Administrator"`, which prompts for a hidden password. An existing user ID is never overwritten. There are no passwords embedded in source files. Session cookies require HTTPS in production.

Schema version 3 adds `is_admin=0` to existing accounts, preserving all records and credentials. A new administrator has no public intern Weekbook. This upgrade does not automatically link Jalil's legacy records to any newly created account.

## Create an intern account from the server

After an approved deployment, run this from the project directory on the server:

```sh
docker compose exec api python app.py create-intern
```

The command asks for the user ID, full name and a hidden initial password (12–128 characters). Names and account IDs are not invented or provisioned automatically by the upgrade. Share each intern's credentials privately.

Optional profile fields can be supplied explicitly:

```sh
docker compose exec api python app.py create-intern \
  --user-id intern0092 --name "Jalil Fasith" \
  --designation "DevOps Intern" --department "Engineering"
```

The password is still prompted securely. Optional flags are `--email`, `--contact` and `--picture` (an HTTPS URL). User IDs are case-insensitive and unique; new IDs allow letters, numbers, dots, underscores and hyphens. For one-time automated provisioning, pass `INTERN_PASSWORD` securely from a secret manager to that command only. Never put passwords in command arguments or commit them to the repository.

Other private commands:

```sh
docker compose exec api python app.py list-interns
docker compose exec api python app.py reset-password --user-id intern0092
docker compose exec api python app.py deactivate --user-id intern0092
docker compose exec api python app.py activate --user-id intern0092
docker compose exec api python app.py read-feedback
docker compose exec api python app.py read-audit
```

Resetting a password or changing account status revokes existing sessions. Deactivation also hides that intern's Weekbook from mentors. These commands require server access; the authenticated administrator panel also supports intern management. Output from `read-feedback` contains private contact information and must be handled accordingly.

## Existing progress and migration

Startup applies transactional, versioned migrations. Schema version 2 creates accounts, journals, journal-scoped weeks and intern sessions. New installations start with an empty directory; new interns start with empty Weekbooks.

For an existing installation:

1. Legacy weeks are copied once into a preserved legacy Weekbook, using the existing public display name. Their publication status and all extended fields are retained. The original `weeks` table remains unchanged as a migration snapshot.
2. Existing profiles are copied into intern accounts. Their employee IDs become login user IDs; their password hashes and personal information are preserved. Their former administrator/user role has no privileged meaning. Each receives an empty personal Weekbook until an explicit legacy assignment is made.
3. Old sessions are not accepted by the new authentication system; everyone signs in again.
4. Case-insensitive duplicate employee IDs cause the migration to fail transactionally rather than overwrite an account. Resolve such conflicts on a backed-up copy before deploying.

The legacy Weekbook is initially read-only because the system cannot safely infer its owner. To attach it to the correct existing intern account:

```sh
docker compose exec api python app.py assign-legacy --user-id intern0092
```

Create the correct account first if it does not exist. Assignment refuses to proceed if that intern already has weeks; it never replaces or merges existing progress silently. It retains all legacy records, removes only the intern's empty placeholder journal, and revokes that intern's sessions. On later restarts, modified or deleted weeks are never recopied from the old snapshot.

## Excel and security

The original four-column workbook (`Week`, `Title`, `Topics`, `Practicals`) is supported. Optional export columns (`Theory`, `Tools`, `Repositories`, `Attachments`, `Status`, `Published`) round-trip correctly. An import changes only the signed-in intern's Weekbook; matching week numbers are updated, other weeks are retained, and invalid workbooks roll back. Four-column imports retain existing extended fields. New imported weeks are published by default; use `Published=0` for drafts. Exports include only the owner's weeks and force user-entered strings to text cells to prevent formula execution.

The API checks ownership using the authenticated session and journal ID for every write and export. Client-supplied owner/account IDs cannot change that scope. Authentication uses salted scrypt password hashes, hashed random session tokens, eight-hour expiry, login rotation, HttpOnly/SameSite cookies, and Secure cookies by default. Changes require a session-bound CSRF header. SQLite values are parameterized. The frontend uses text nodes and Nginx sends a restrictive content-security policy. The current `/api/admin/` routes enforce administrator authentication and CSRF checks. Obsolete `/api/profiles` and `/api/dashboard` routes remain unavailable.

The database file is mode 0600. Protect host access and backups, and use encrypted disks/backups if required; individual database fields are not separately encrypted. Supporting attachments and profile pictures currently use HTTPS links, not binary uploads.

## Verify without production deployment

```sh
python -m pip install -r api/requirements.txt
python -m unittest discover -s api -v
node --check web/app.js
REGISTRY=weekbook-check WEB_PORT=18182 COOKIE_SECURE=false \
  docker compose -p weekbook-check up -d --build --wait
```

CI creates two temporary intern accounts and runs `scripts/smoke.py` against its isolated instance. The smoke check covers anonymous viewing, denied mentor writes, intern login, cross-intern denial, Excel import/export and logout. It uses week 999 and must never run against real data. CI is validation-only; no deployment workflow was added. Existing independent CI and AWS connectivity workflows are preserved.

## Approved deployment and rollback

Deploy only after explicit approval. Provision the requested administrator separately using a hashed password; never create real intern accounts or assign existing progress without an explicit action.

1. Review the source and pass CI. Record the current image tag and Compose project name. Preserve the current project name and the named `journal` volume; do not run `docker compose down -v`.
2. Before starting the new version, take a consistent SQLite backup using its backup API, copy it to protected storage outside the application volume, and verify restoration against a test copy. Retain the current images. Test this migration on the restored copy first.
3. Keep the existing EC2 host Nginx domain/certificates and reverse proxy to `127.0.0.1:8181` (or the configured `WEB_PORT`). Use HTTPS and `COOKIE_SECURE=true`. The outer proxy must allow at least 1 MiB uploads. `COOKIE_SECURE=false` is only for isolated local HTTP testing.
4. During the explicitly approved maintenance window, build/pull the reviewed images and run `docker compose up -d --wait`. Startup applies migrations automatically. Check health and logs.
5. Create the required intern accounts, explicitly assign the legacy Weekbook to its owner if applicable, and privately deliver credentials. Verify mentor read-only access and each intern's separate progress.
6. For rollback, stop the new version and restore both the prior image and the verified pre-upgrade database backup during an approved maintenance window. Retain a copy of the current database first. Old versions use the old tables and will not see new per-intern edits; running an old image against the migrated database is not a complete rollback. Restoring a backup discards later edits.

## Operational limits

- SQLite is intended for a single instance and local persistent volume, not a database file shared across hosts.
- Login and feedback limits use the direct API peer and ignore untrusted forwarding headers. Behind the bundled Nginx, requests share a conservative budget of 10 login attempts and 5 feedback submissions per 15 minutes. Larger audiences need reviewed per-client edge limits/trusted-proxy configuration before changing these limits.
- No self-service registration, email delivery, password recovery or MFA is included. Password resets use the authenticated administrator panel or private operator commands.
- Private feedback and audit history are retained in the database; retention and encrypted backup policies remain operator decisions.
