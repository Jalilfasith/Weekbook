#!/usr/bin/env bash
set -euo pipefail
[[ $SHA =~ ^[a-f0-9]{40}$ && $1 =~ ^(deploy|rollback|rehearse)$ ]]
if [[ $TRANSPORT == ssh ]]; then
  [[ $SSH_HOST =~ ^[a-zA-Z0-9][A-Za-z0-9.-]*$ ]]
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  printf '%s\n' "$SSH_KEY" > "$tmp/key"
  chmod 600 "$tmp/key"
  printf '%s\n' "$SSH_KNOWN_HOSTS" > "$tmp/hosts"
  ssh -i "$tmp/key" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$tmp/hosts" "wbdeploy@$SSH_HOST" "$1 $SHA"
  exit 0
fi
[[ $TRANSPORT == ssm && $INSTANCE =~ ^i-[0-9a-f]{8,17}$ ]]
id=$(aws ssm send-command --document-name WeekbookRelease --document-version 1 --instance-ids "$INSTANCE" --timeout-seconds 120 --parameters "Operation=$1,Release=$SHA" --query Command.CommandId --output text)
echo "SSM command $id"
for _ in {1..110}; do
  sleep 9
  if ! result=$(aws ssm get-command-invocation --command-id "$id" --instance-id "$INSTANCE" --output json 2>ssm.err); then
    grep -q InvocationDoesNotExist ssm.err && continue
    cat ssm.err
    exit 1
  fi
  status=$(jq -r .Status <<<"$result")
  case "$status" in
    Pending|InProgress|Delayed|Cancelling) continue ;;
    Success) jq -r .StandardOutputContent <<<"$result"; exit 0 ;;
    *) jq -r '.Status,.StandardOutputContent,.StandardErrorContent' <<<"$result"; exit 1 ;;
  esac
done
echo "SSM status unknown. Inspect $id before retrying." >&2
exit 1
