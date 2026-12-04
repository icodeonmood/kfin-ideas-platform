#!/usr/bin/env bash
# Throwaway (BLD-D047), never lands: lint and types on the changed files, every web unit test, the formatter's changes.
git fetch -q --depth=40 origin d/width-try-3
cd apps/web || exit 1
FILES=$(git diff --name-only --relative 7be2353d HEAD -- . | grep -E 'tsx?$')
echo "== FILES"; echo "$FILES"
echo "== ESLINT"; npx eslint $FILES
echo "== TSC"; npx tsc --noEmit
echo "== UNIT"; npx vitest run
echo "== FORMAT"; npx prettier --write $FILES; git --no-pager diff -- .
echo "== END"
exit 0
