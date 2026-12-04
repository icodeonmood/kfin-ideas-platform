#!/usr/bin/env bash
# Throwaway (BLD-D047), never lands: lint and types on the changed files, the red proof for the S1 cursor, every web unit
# test, and what the formatter would change.
git fetch -q --depth=40 origin d/width-try-1
cd apps/web || exit 1
FILES=$(git diff --name-only --relative 7be2353d HEAD -- . | grep -E 'tsx?$')
echo "== FILES"; echo "$FILES"
echo "== ESLINT"; npx eslint $FILES
echo "== TSC"; npx tsc --noEmit
echo "== RED: the S1 cursor tests on lane C's commit alone"
git show 4f6723b1:apps/web/src/components/compose/interview.tsx > src/components/compose/interview.tsx
git show 4f6723b1:apps/web/src/components/compose/draft-panel.tsx > src/components/compose/draft-panel.tsx
npx vitest run tests/unit/s04-variants.test.ts -t 'the cursor stays'
git show HEAD:apps/web/src/components/compose/interview.tsx > src/components/compose/interview.tsx
git show HEAD:apps/web/src/components/compose/draft-panel.tsx > src/components/compose/draft-panel.tsx
echo "== UNIT"; npx vitest run
echo "== FORMAT"; npx prettier --write $FILES; git --no-pager diff -- .
echo "== END"
exit 0
