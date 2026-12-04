#!/usr/bin/env bash
# Throwaway (BLD-D047), never lands: the final tests on main's app code (7be2353d). It stays in place, so the stack the
# browser tests open is built from it too.
git fetch -q --depth=60 origin d/width-red-2
cd apps/web || exit 1
git diff --name-only --relative 7be2353d HEAD -- src | while read -r f; do
  if git cat-file -e "7be2353d:apps/web/$f" 2>/dev/null; then git show "7be2353d:apps/web/$f" > "$f"; else rm "$f"; fi
done
echo "== LEFT (nothing: the app is main's)"; git --no-pager diff --stat 7be2353d -- src
echo "== RED UNIT"
npx vitest run tests/unit/c260-older-draft-read.test.ts tests/unit/s05-check.test.ts tests/unit/inbox-reader.test.ts tests/unit/s04-variants.test.ts tests/unit/vacc-teamup.test.ts
for t in s04-variants vacc-teamup; do git show "7be2353d:apps/web/tests/unit/$t.test.ts" > "tests/unit/$t.test.ts"; done  # the build type-checks them
echo "== END"
exit 0
