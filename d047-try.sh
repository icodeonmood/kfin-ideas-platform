#!/usr/bin/env bash
# Throwaway (BLD-D047), never lands: the review's fixes. Each new test on the code before it, then everything with it.
git fetch -q --depth=60 origin d/width-try-4
cd apps/web || exit 1
FILES="tests/unit/s05-check.test.ts tests/unit/inbox-reader.test.ts src/app/share/[id]/check/parts.tsx"
P="src/app/share/[id]/check/parts.tsx"
echo "== ESLINT"; npx eslint "tests/unit/s05-check.test.ts" "tests/unit/inbox-reader.test.ts" "$P"
echo "== TSC"; npx tsc --noEmit
echo "== FORMAT"; npx prettier --write "tests/unit/s05-check.test.ts" "tests/unit/inbox-reader.test.ts" "$P"; git --no-pager diff -- .
echo "== RED 1: Check it's tests on 11b340dc"
git show "11b340dc:apps/web/$P" > "$P"
npx vitest run tests/unit/s05-check.test.ts -t 'while a line is still being saved|once the draft is merged' 2>&1 | grep -E '✓|×|Tests|AssertionError|expected' 
echo "== RED 2: the simple rule (close only on the saved words), which puts old words back after Escape"
git show "HEAD:apps/web/$P" > "$P"
perl -0pi -e 's/const done = now === v \|\| \(!line\.saving && now === line\.opened\.trim\(\)\);/const done = now === v;/' "$P"
git --no-pager diff --stat -- "$P"
npx vitest run tests/unit/s05-check.test.ts -t 'while a line is still being saved|once the draft is merged' 2>&1 | grep -E '✓|×|Tests|AssertionError|expected'
git show "HEAD:apps/web/$P" > "$P"
echo "== RED 3: the Inbox test on main e839a4ee"
for f in inbox-reader teamup-request; do git show "e839a4ee:apps/web/src/app/inbox/$f.tsx" > "src/app/inbox/$f.tsx"; done
npx vitest run tests/unit/inbox-reader.test.ts 2>&1 | grep -E '✓|×|Tests|AssertionError|expected'
for f in inbox-reader teamup-request; do git show "HEAD:apps/web/src/app/inbox/$f.tsx" > "src/app/inbox/$f.tsx"; done
echo "== UNIT"; npx vitest run
echo "== END"
exit 0
