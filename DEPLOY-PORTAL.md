# Weekbook portal v5 • laptop to EC2

Start from the existing JWT version of Jalilfasith/Weekbook on main. The patch was based on f27e8d70ca1b8be78907cda72127476da67f581b. Do not reapply the earlier authentication patch. Keep your current Compose directory and volume. Never run docker compose down -v. The laptop and EC2 databases stay separate.

## 1. Laptop

Download Weekbook-Portal.patch to Downloads. Open Terminal and run each block in order. Stop if any command fails. Check git status first. Preserve any new uncommitted edits before continuing.

```bash
cd ~/Desktop/weekbook
git status -sb
docker compose ps
git switch main
git pull --ff-only origin main
git switch -c feature/intern-portal
git apply --check ~/Downloads/Weekbook-Portal.patch && git apply ~/Downloads/Weekbook-Portal.patch
bash scripts/deploy-portal.sh local
```

Both existing containers must be running. The script tags the old images, builds, briefly stops web traffic, backs up the SQLite database, checks integrity and compares the original accounts, journals, weeks, settings and feedback before starting the new web service. It prints the backup directory. Keep a protected copy off the host. Old sessions may require a new sign-in.

Visit http://localhost:8181/ in a private window. If the old UI appears, press Ctrl+Shift+R. Test approval and editing with disposable local accounts. Check the role walkthrough below. If Node and Python are installed, the same tests run in GitHub CI.

```bash
git add api web scripts AUTH.md README.md UPGRADE.md DEPLOY-PORTAL.md
git diff --cached --stat
git commit -m "Add approval-based intern journals, profiles and mentor resources"
git push -u origin feature/intern-portal
```

Open https://github.com/Jalilfasith/Weekbook/compare/main...feature/intern-portal and create the pull request. Check Weekbook CI at https://github.com/Jalilfasith/Weekbook/actions. Merge after it passes. Wait for main CI. Your existing CI does not deploy to AWS.

## 2. EC2

Use AWS Console → EC2 → Instances → your existing Ubuntu instance → Connect → EC2 Instance Connect. Alternatively use ssh -i /path/to/key.pem ubuntu@YOUR_CURRENT_PUBLIC_IP from your laptop. Use the original deployment checkout. Do not clone over it.

```bash
DIR=$(docker inspect weekbook-api-1 --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}')
printf '%s\n' "$DIR"
cd "$DIR"
docker compose ps
git status -sb
git remote -v
```

Check that DIR is the expected Weekbook directory, both services are healthy, and Git is clean on main. Resolve any local edits before pulling. Avoid a hard reset. Run during a quiet period. The script requires the current JWT schema, Python 3 and Docker Compose.

```bash
git pull --ff-only origin main
bash scripts/deploy-portal.sh ec2
```

The EC2 mode sets secure cookies for the rollout. Keep COOKIE_SECURE=true in the server .env for future restarts. The Compose default is true. Existing HTTPS, DNS and Nginx can remain unchanged. Keep 8181 bound to loopback.

```bash
docker compose ps
docker compose logs --tail=30 api
curl -fsS http://127.0.0.1:8181/api/health
curl -fsS https://weekbook.duckdns.org/api/health
curl -s -o /dev/null -w '%{http_code}\n' https://weekbook.duckdns.org/api/admin/requests
curl -s -o /dev/null -w '%{http_code}\n' https://weekbook.duckdns.org/api/resources
```

Both private endpoints should return 401 while signed out. Open https://weekbook.duckdns.org/ in a private window. Your existing admin credentials remain valid. If there is no admin, create one at a trusted EC2 shell with the command below and enter the password privately.

```bash
docker compose exec api python app.py create-admin --user-id wb-operator --name "Weekbook Administrator"
```

## 3. Role walkthrough

1. Public visitors choose Mentor View at /#interns. Search by name or department. Only published weeks and the public profile fields should appear.
2. A new intern chooses Request an account, selects intern and submits the form. The password is hashed. Requests appear in Admin Panel, without email notifications. No account or journal exists until approval. Existing read-only users can sign in through Intern Login and request access from My Profile.
3. Admin Login → Account requests. Verify identity separately, especially mentor requests. Email ownership is not verified. Choose Approve intern, Approve mentor or Reject. Approval creates the account and an empty journal for an intern. Existing approved interns already have access. If prompted, link preserved legacy records only to the correct empty intern journal. Never import an old backup over another intern.
4. Intern Login opens My Weekbook. Add, edit, publish, unpublish or delete only your own weeks. Excel → download template → import .xlsx up to 1 MiB. Matching week numbers update existing rows. New rows default to published, so set Published to 0 for drafts. Export before large imports.
5. My Profile → choose a static PNG up to 1 MiB and 2048 pixels per side. Photos are resized and re-encoded. Name, department, designation, photo and GitHub link are public. Enter a GitHub username or https://github.com/username. This is a public link without OAuth or repository access. Email and phone remain private.
6. Approved mentors use Mentor sign-in for sharing → Resources → Share a resource. Add an HTTPS link, title, topic and notes. Interns browse and search. Mentors remove their own links. Admins can remove any link. Use externally hosted files with appropriate sharing permissions. The resource library is private to approved accounts. To deactivate a mentor, use docker compose exec api python app.py deactivate --user-id USERNAME from the server.
7. Test with two interns. A different intern’s /#manage/ID must be blocked. Test logout, refresh and the public draft filter. Avoid destructive tests on production records.

## 4. Recovery

If a build fails, the original web container should still be running. Check docker compose logs --tail=80 api web. If the migration or record comparison fails, the web service stays stopped after the backup. Keep the printed backup path. Inspect the before and after files, mount and service logs. Do not delete any volume. An empty directory usually means the wrong Compose project or mount.

To roll back the application images on an unchanged JWT v4 installation, use the original images tagged by the script. Migration 5 only adds tables and columns. The old version does not enforce approval or support new portal functions, so restrict traffic during recovery. This rolls back images only and leaves the database in place.

```bash
ls -td ~/weekbook-backups/portal-*
# Replace the following with the actual backup folder name.
TAG_OLD=portal-XXXXXXXX
docker image inspect "weekbook-backup/api:$TAG_OLD" "weekbook-backup/web:$TAG_OLD" >/dev/null
REGISTRY=weekbook-backup TAG="$TAG_OLD" COOKIE_SECURE=true docker compose up -d --no-build --pull never --wait
```

For laptop rollback use COOKIE_SECURE=false. If data is damaged, preserve a second copy of the current volume before considering restoration. Restoring records.sqlite3 can lose later work. Never overwrite a live SQLite file. The backup contains private data and credentials. Do not commit it.
