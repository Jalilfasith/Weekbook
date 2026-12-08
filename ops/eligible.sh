#!/usr/bin/env bash
set -euo pipefail
[[ $SHA =~ ^[a-f0-9]{40}$ ]]
[[ $(gh api "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha) == "$SHA" ]] || { echo "Stale CI result"; exit 1; }
gh api "repos/$GITHUB_REPOSITORY/commits/$SHA/pulls" |
 jq -e --arg sha "$SHA" --arg repo "$GITHUB_REPOSITORY" 'any(.[];
 .merged_at != null and .merge_commit_sha == $sha and .base.ref == "main" and
 .base.repo.full_name == $repo and .head.repo.full_name == $repo and
 (.head.ref | startswith("feature/")))' >/dev/null || { echo "No matching merged feature PR"; exit 1; }
