#!/usr/bin/env bash
# Throwaway (BLD-D050), never lands: lint, types and formatting of the changed files.
BASE=114f2575e412a6a6dedd0634e451c8fe5f0352e5
git fetch -q --depth=40 origin "$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)" d/light-unit-1
cd apps/web || exit 1
FILES=$(git diff --name-only --relative $BASE HEAD -- . | grep -E '(tsx?|css)$')
echo "== FILES"; echo "$FILES"
echo "== ESLINT"; npx eslint $(echo "$FILES" | grep -E 'tsx?$')
echo "== TSC"; npx tsc --noEmit
echo "== FORMAT"; npx prettier --write $FILES; git --no-pager diff -- .
echo "== END"
exit 0
