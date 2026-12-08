#!/usr/bin/env bash
set -euo pipefail
scanner=aquasec/trivy:0.75.0
docker pull "$scanner"
cache=$(mktemp -d)
scan() {
  docker run --rm -v "$cache:/root/.cache/trivy" -v "$PWD:/src:ro" "$scanner" "$@"
}
failed=0
scan fs --scanners vuln,secret --severity HIGH,CRITICAL --exit-code 1 /src/api || failed=1
for service in api web; do
  echo "Scanning $REGISTRY/$service:$TAG"
  file=$(mktemp)
  docker save "$REGISTRY/$service:$TAG" > "$file"
  docker run --rm -v "$cache:/root/.cache/trivy" -v "$file:/image.tar:ro" "$scanner" image --input /image.tar --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 || failed=1
  rm -f "$file"
done
exit "$failed"
