#!/usr/bin/env bash
# Run from the existing Weekbook repository after applying or pulling the update.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
case "${1:-}" in
  local) export COOKIE_SECURE=false ;;
  ec2) export COOKIE_SECURE=true ;;
  *) echo "Usage: bash scripts/deploy-portal.sh local|ec2"; exit 2 ;;
esac
api=$(docker compose ps -q api)
web=$(docker compose ps -q web)
[[ -n "$api" && -n "$web" ]] || { echo "Existing services required. Check Compose directory."; exit 1; }
volume() { docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' "$1"; }
old=$(volume "$api")
[[ -n "$old" ]] || { echo "Existing /data mount missing"; exit 1; }
docker compose exec -T api python -c 'import app; assert app.DB.is_file() and app.DB.stat().st_size>0'
mkdir -p "$HOME/weekbook-backups"
b=$(mktemp -d "$HOME/weekbook-backups/portal-XXXXXXXX")
echo "Keep this backup directory: $b"
printf '%s\n' "$old" > "$b/mount"
for service in web api; do
  image=$(docker inspect -f '{{.Image}}' "$(docker compose ps -q "$service")")
  docker image tag "$image" "weekbook-backup/$service:$(basename "$b")"
done
docker compose build
# Stop browser writes only after a successful build.
docker compose stop web
trap 'echo "Deployment interrupted. Check docker compose ps and backup directory $b"; docker compose start web || true' ERR
cat >"$b/check.py" <<'PY'
import app,sys,sqlite3,hashlib
assert app.DB.is_file()
src=app.connect()
db=sqlite3.connect(sys.argv[1])
src.backup(db)
assert db.execute("pragma integrity_check").fetchone()[0]=="ok"
assert not db.execute("pragma foreign_key_check").fetchall()
if sys.argv[1]==":memory:":
    assert db.execute("select 1 from schema_migrations where version=5").fetchone()
for table in ("accounts","journals","journal_weeks","weeks","settings","feedback"):
    cols="id,user_id,full_name,picture,designation,department,email,contact,active,password_hash,is_admin" if table=="accounts" else "*"
    rows=db.execute("SELECT "+cols+" FROM "+table+" ORDER BY rowid").fetchall()
    print(table,len(rows),hashlib.sha256(repr(rows).encode()).hexdigest())
db.close()
PY
snap="/tmp/$(basename "$b").sqlite3"
docker compose exec -T api python - "$snap" <"$b/check.py" >"$b/before"
docker compose cp "api:$snap" "$b/records.sqlite3"
chmod 600 "$b/records.sqlite3"
python3 - "$b/records.sqlite3" <<'PY'
import sqlite3,sys
d=sqlite3.connect("file:"+sys.argv[1]+"?mode=ro",uri=True)
assert d.execute("pragma integrity_check").fetchone()[0]=="ok"
print("Verified backup. Weeks:",d.execute("select count(*) from journal_weeks").fetchone()[0])
PY
docker compose exec -T api rm -- "$snap"
trap - ERR
docker compose up -d --no-build --wait api
[[ "$(volume "$(docker compose ps -q api)")" == "$old" ]] || { echo "Mount changed. Web stays stopped."; exit 1; }
docker compose exec -T api python - :memory: <"$b/check.py" >"$b/after"
diff -u "$b/before" "$b/after" || { echo "Data mismatch. Web stays stopped. Inspect backup."; exit 1; }
docker compose up -d --no-build --wait
docker compose ps
cut -d' ' -f1,2 "$b/after"
echo "Migration 5 verified. Backup: $b"
