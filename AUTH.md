> **Portal v5** — See [DEPLOY-PORTAL.md](DEPLOY-PORTAL.md) for the current permissions and deployment procedure. Earlier admin-only editing instructions below are superseded.

# Weekbook authentication upgrade

This version preserves the WSGI API, SQLite journal volume, Nginx and vanilla JavaScript hash router. It supersedes the old intern editing instructions in the historical guides.

## Apply and run

The patch is relative to the local working files, including the pre-existing admin changes and api/test_admin.py. Keep those changes. From the original checkout, run git apply --check on the supplied patch before git apply. The full source archive is an alternative. Do not apply both. Keep the existing Compose project name and volume. Back up the SQLite database and current source before restarting. For example, on the existing host with the API running, use an online SQLite backup and copy it outside the web root.

```sh
umask 077
docker compose exec -T api python -c 'import sqlite3,app; app.connect().backup(sqlite3.connect("/tmp/before-auth.db"))'
docker compose cp api:/tmp/before-auth.db ./before-auth.db
docker compose exec -T api rm /tmp/before-auth.db
docker compose up -d --build --wait
```

Protect the backup as sensitive data. Keep COOKIE_SECURE=true behind HTTPS and keep the API off public ports. Never run docker compose down -v during this upgrade. Existing admins sign in with their current username. If needed, create a new administrator from a trusted server terminal using an unused username and a strong unique password at the prompt.

```sh
docker compose exec api python app.py create-admin --user-id wb-operator --name "Weekbook Administrator"
```

Registration never promotes an account. It creates a restricted accounts row with is_admin=0 and no journal. Intern creation is separate. Existing non-admin intern accounts become read-only. Email login requires a unique nonempty email. Legacy duplicates must use usernames until corrected. Email ownership is not verified. Public registration is not a method of claiming a journal.

## Data and authentication

Migration 4 clears old sessions once and adds intern_sessions.signing_key. The server generates a random 256-bit HS256 key per session and replaces it on refresh. The opaque refresh credential is stored only as a SHA-256 digest in SQLite. Both cookies are HttpOnly, SameSite Strict and Secure by default. JWTs last ten minutes and are bound to the session, account, issuer and audience. The absolute session lifetime is eight hours. Refresh consumes the old row in a write transaction. Logout deletes it, invalidating both credentials. Account status and role come from SQLite for every protected request. Protect the database and its backups as signing material.

Passwords use bcrypt cost 12 over a fixed-length SHA-256 hex digest to support long Unicode passwords. Existing scrypt hashes upgrade on successful login. The session endpoint supplies a synchronizer token for X-CSRF-Token on all writes, including login, registration, refresh and logout. Login and registration quotas use the API peer address. Behind a shared proxy these quotas can be shared across clients. Configure trusted proxy address handling and edge throttling before high-volume deployment.

## Routes

| Access | Endpoints |
| --- | --- |
| Public | GET /api/interns, /api/interns/{journal}/weeks, /api/settings (title and introduction), /api/health |
| Session | GET /api/session, POST /api/register, /api/login, /api/refresh, /api/logout |
| Signed in | GET /api/profile |
| Admin | GET and POST /api/admin/interns, PUT and DELETE /api/admin/interns/{account}, GET /api/admin/legacy, POST /api/admin/interns/{account}/assign-legacy |
| Admin | GET /api/interns/{journal}/weeks?manage=1, PUT and DELETE /api/interns/{journal}/weeks/{number}, POST weeks/import and GET weeks/export under that journal |
| Admin | PUT /api/settings, POST /api/feedback |

PUT saves the full weekly record including activities and the published boolean. The existing Excel behavior publishes new rows by default. Set Published to 0 for drafts. Mentor reads always filter to published rows, even for signed-in admins. The admin panel has a Manage weeks button for active interns. Link preserved legacy records to the correct empty intern before editing. Restricted users go to their own profile after login. Admins go to the dashboard. Logout returns to login.

## Verification

Run python -m pip install -r api/requirements.txt in a virtual environment, then python -m unittest discover -s api -v and node scripts/test-routes.cjs. CI additionally runs scripts/smoke.py on disposable Compose data. Never run the smoke test against production.

Before release, check HTTPS cookie flags, registration, admin login, #admin and #manage/1 redirects in a private browser, draft visibility in another browser, refresh after ten minutes, logout and browser Back. For rollback stop services and restore the pre-migration database and matching source together. Do not run older code on the migrated database.
