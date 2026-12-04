#!/usr/bin/env bash
# Throwaway (BLD-D051), never lands: lint, types and formatting of the changed test.
cd apps/web || exit 1
F="e2e/width-change.spec.ts"
echo "== ESLINT"; npx eslint $F e2e/bar-height.spec.ts
echo "== TSC"; npx tsc --noEmit
echo "== FORMAT"; npx prettier --write $F; git --no-pager diff -- .
echo "== END"
exit 0
