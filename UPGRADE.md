# Weekbook: interns and mentors

The current application has **intern accounts and anonymous mentor visitors**, with no administrator panel and no public registration. The original cream background, dark-green cards, lime accents, serif heading, weekly archive, and mobile-responsive layout are retained.

## How it works

- The home page lists active interns by name, designation and department. A mentor opens an intern's Weekbook to view published progress without signing in.
- Each intern receives a unique user ID and password from the operator. Signing in opens that intern's own Weekbook.
- Interns can add, edit, delete, import and export only their own weeks. Each intern has a separate set of week numbers, so multiple interns can have Week 1.
- Draft weeks are visible only to their owner. Interns viewing another intern's Weekbook have the same read-only view as mentors.
- User IDs, email addresses, contact numbers, passwords and private drafts are excluded from the public directory. The signed-in intern can see their own private profile.
- Feedback remains private to the operator and is not exposed through any browser listing endpoint. The operator can read feedback and audit records through private commands.
- Accounts are created, activated, deactivated and reset through private commands on the server. There is no administrator login, account-creation API or public signup page. Old administrator credentials do not grant cross-intern privileges.

## Create an intern account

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

Resetting a password or changing account status revokes existing sessions. Deactivation also hides that intern's Weekbook from mentors. These commands require server access; there is no equivalent browser administrator panel. Output from `read-feedback` contains private contact information and must be handled accordingly.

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

The API checks ownership using the authenticated session and journal ID for every write and export. Client-supplied owner/account IDs cannot change that scope. Authentication uses salted scrypt password hashes, hashed random session tokens, eight-hour expiry, login rotation, HttpOnly/SameSite cookies, and Secure cookies by default. Changes require a session-bound CSRF header. SQLite values are parameterized. The frontend uses text nodes and Nginx sends a restrictive content-security policy. Administrative browser routes from the previous version are removed.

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

The source upgrade does not deploy to EC2, change production data, create real intern credentials, or assign existing progress to a person.

1. Review the source and pass CI. Record the current image tag and Compose project name. Preserve the current project name and the named `journal` volume; do not run `docker compose down -v`.
2. Before starting the new version, take a consistent SQLite backup using its backup API, copy it to protected storage outside the application volume, and verify restoration against a test copy. Retain the current images. Test this migration on the restored copy first.
3. Keep the existing EC2 host Nginx domain/certificates and reverse proxy to `127.0.0.1:8181` (or the configured `WEB_PORT`). Use HTTPS and `COOKIE_SECURE=true`. The outer proxy must allow at least 1 MiB uploads. `COOKIE_SECURE=false` is only for isolated local HTTP testing.
4. During the explicitly approved maintenance window, build/pull the reviewed images and run `docker compose up -d --wait`. Startup applies migrations automatically. Check health and logs.
5. Create the required intern accounts, explicitly assign the legacy Weekbook to its owner if applicable, and privately deliver credentials. Verify mentor read-only access and each intern's separate progress.
6. For rollback, stop the new version and restore both the prior image and the verified pre-upgrade database backup during an approved maintenance window. Retain a copy of the current database first. Old versions use the old tables and will not see new per-intern edits; running an old image against the migrated database is not a complete rollback. Restoring a backup discards later edits.

## Operational limits

- SQLite is intended for a single instance and local persistent volume, not a database file shared across hosts.
- Login and feedback limits use the direct API peer and ignore untrusted forwarding headers. Behind the bundled Nginx, requests share a conservative budget of 10 login attempts and 5 feedback submissions per 15 minutes. Larger audiences need reviewed per-client edge limits/trusted-proxy configuration before changing these limits.
- No self-service registration, email delivery, password recovery or MFA is included. Password resets remain private operator commands.
- Private feedback and audit history are retained in the database; retention and encrypted backup policies remain operator decisions.
