#!/usr/bin/env bash
# Throwaway (BLD-D046), never lands: lint, types and formatting of the changed files, then the helper's own tests with the
# old helper (they must fail) and with the new one, 20 times each. They need no stack, only the browser.
git fetch -q --depth=60 origin d/axe-try-1
cd apps/web || exit 1
FILES="e2e/helpers.ts e2e/helpers.spec.ts e2e/width-change.spec.ts"
echo "== ESLINT"; npx eslint $FILES
echo "== TSC"; npx tsc --noEmit
echo "== FORMAT"; npx prettier --write $FILES; git --no-pager diff -- .
npx playwright install chromium >/dev/null 2>&1
echo "== OLD HELPER (must fail)"
cp e2e/helpers.ts /tmp/new-helpers.ts
perl -pi -e 's/await resizeTo\(page, \{ width: 320/await page.setViewportSize({ width: 320/; s/await resizeTo\(page, size\)/await page.setViewportSize(size)/' e2e/helpers.ts
git --no-pager diff --stat -- e2e/helpers.ts
npx playwright test e2e/helpers.spec.ts --retries 0 --repeat-each 20 --reporter=line 2>&1 | tail -60
cp /tmp/new-helpers.ts e2e/helpers.ts
echo "== NEW HELPER"
npx playwright test e2e/helpers.spec.ts --retries 0 --repeat-each 20 --reporter=line 2>&1 | tail -20
git --no-pager diff --stat -- .
# The app as main has it, so the repeats below show what the helper alone does (BLD-D047 is not in it).
git diff --name-only --relative 7be2353d HEAD -- src | while read -r f; do
  if git cat-file -e "7be2353d:apps/web/$f" 2>/dev/null; then git show "7be2353d:apps/web/$f" > "$f"; else rm "$f"; fi
done
for t in s04-variants vacc-teamup; do git show "7be2353d:apps/web/tests/unit/$t.test.ts" > "tests/unit/$t.test.ts"; done
echo "== APP IS MAIN'S"; git --no-pager diff --stat 7be2353d -- src
echo "== END"
exit 0
