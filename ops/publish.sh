#!/usr/bin/env bash
set -euo pipefail
[[ $SHA =~ ^[a-f0-9]{40}$ && $REGISTRY == "$ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com/weekbook" ]]
host=${REGISTRY%/weekbook}
aws ecr get-login-password | docker login --username AWS --password-stdin "$host"
trap 'docker logout "$host" >/dev/null' EXIT
version="v${GITHUB_RUN_NUMBER}-${GITHUB_RUN_ATTEMPT}"
for name in api web; do
  image="$REGISTRY/$name"
  # On retry reuse an immutable SHA only if the scanned local image matches.
  if aws ecr describe-images --repository-name "weekbook/$name" --image-ids "imageTag=$SHA" >/dev/null 2>ecr.err; then
    local_id=$(docker image inspect "$image:$SHA" -f '{{.Id}}')
    docker pull "$image:$SHA"
    [[ $(docker image inspect "$image:$SHA" -f '{{.Id}}') == "$local_id" ]] || { echo "Immutable SHA differs. Use a new reviewed commit."; exit 1; }
  else
    grep -q ImageNotFoundException ecr.err || { cat ecr.err; exit 1; }
    docker push "$image:$SHA"
  fi
  docker tag "$image:$SHA" "$image:$version"
  docker push "$image:$version"
  echo "$name $SHA $version" >> "$GITHUB_STEP_SUMMARY"
done
