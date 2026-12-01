#!/usr/bin/env bash
# Run from the laptop's Weekbook checkout after merging the pull request.
set -euo pipefail
repo=Jalilfasith/Weekbook
git fetch origin main
sha=$(git rev-parse FETCH_HEAD)
echo "Waiting for Weekbook CI on main at $sha"
run_id=""
for attempt in {1..24}; do
  run_id=$(gh run list --repo "$repo" --workflow ci.yml --branch main \
    --event push --commit "$sha" --limit 1 --json databaseId --jq '.[0].databaseId // empty')
  [[ -n "$run_id" ]] && break
  sleep 5
done
[[ -n "$run_id" ]] || { echo "No main CI run found for $sha."; exit 1; }
gh run watch "$run_id" --repo "$repo" --exit-status

ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes \
  -i "${WEEKBOOK_KEY:-$HOME/.ssh/weekbook-actions}" \
  "${WEEKBOOK_HOST:-ubuntu@3.26.28.180}" bash -se -- "$sha" <<'REMOTE'
set -euo pipefail
sha=$1
api=$(docker ps -q --filter label=com.docker.compose.project=weekbook --filter label=com.docker.compose.service=api)
[[ -n "$api" ]] || { echo "Weekbook API is not running."; exit 1; }
cd "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$api")"
exec 9>".git/weekbook-update.lock"
flock 9
[[ "$(git branch --show-current)" == main ]] && git diff --quiet HEAD -- || {
  echo "EC2 needs a clean main checkout."; exit 1;
}
git fetch origin main
[[ "$(git rev-parse FETCH_HEAD)" == "$sha" ]] || { echo "A newer commit is on main. Run again."; exit 1; }
git merge-base --is-ancestor HEAD "$sha"
export COMPOSE_PROJECT_NAME=weekbook
web=$(docker compose ps -q web)
port=$(docker inspect -f '{{(index (index .NetworkSettings.Ports "8080/tcp") 0).HostPort}}' "$web")
export WEB_PORT="$port"
git merge --ff-only "$sha"
docker compose up -d --build --wait
curl -fsS "http://127.0.0.1:$port/api/health"
curl -fsS "http://127.0.0.1:$port/" | grep -F 'My learning tracker' > /dev/null
echo "Weekbook is healthy at commit $sha."
REMOTE
