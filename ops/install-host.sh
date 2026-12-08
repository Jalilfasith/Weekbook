#!/usr/bin/env bash
set -euo pipefail
[[ $EUID == 0 && $# == 2 && $1 =~ ^[0-9]{12}$ && $2 =~ ^[a-z]{2}-[a-z]+-[0-9]+$ ]]
cd "$(dirname "$0")/.."
for bin in aws docker jq curl python3 flock; do command -v "$bin"; done
[[ $(uname -m) == x86_64 ]] || { echo "Configure an ARM runner for ARM hosts"; exit 1; }
api=$(docker compose -p weekbook ps -q api)
web=$(docker compose -p weekbook ps -q web)
[[ -n $api && -n $web ]]
volume=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$api")
port=$(docker inspect -f '{{(index (index .NetworkSettings.Ports "8080/tcp") 0).HostPort}}' "$web")
[[ $volume == weekbook_journal && $port =~ ^[0-9]+$ ]]
docker compose -p weekbook exec -T api python -c 'import app; assert app.connect().execute("select max(version) from schema_migrations").fetchone()[0]==5'
[[ ! -e /etc/weekbook && ! -e /usr/local/sbin/weekbook-release ]] || { echo "Review existing installation first"; exit 1; }
install -d -m 700 /etc/weekbook
install -m 600 compose.yaml ops/probe.sh /etc/weekbook/
install -m 700 ops/weekbook-release /usr/local/sbin/weekbook-release
printf 'ECR=%s.dkr.ecr.%s.amazonaws.com\nAWS_REGION=%s\nWEB_PORT=%s\nVOLUME=%s\n' "$1" "$2" "$2" "$port" "$volume" >/etc/weekbook/host.env
echo "Installed. No service changes."
