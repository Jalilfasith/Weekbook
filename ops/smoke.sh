#!/usr/bin/env bash
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${COMPOSE_PROJECT_NAME:-} == wbci ]]
export COOKIE_SECURE=false
export INTERN_USER_ID=ci-intern SECOND_INTERN_USER_ID=ci-other
INTERN_PASSWORD=$(openssl rand -hex 24)
export INTERN_PASSWORD
echo "::add-mask::$INTERN_PASSWORD"
docker compose up -d --no-build --wait --wait-timeout 100
docker compose exec -T web nginx -t
for id in "$INTERN_USER_ID" "$SECOND_INTERN_USER_ID"; do
  docker compose exec -T -e INTERN_PASSWORD api python app.py create-intern --user-id "$id" --name "$id"
done
ADMIN_PASSWORD="$INTERN_PASSWORD" docker compose exec -T -e ADMIN_PASSWORD api python app.py create-admin --user-id ci-admin
python scripts/smoke.py
