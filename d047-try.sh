#!/usr/bin/env bash
# Throwaway (BLD-D047), never lands: lint and types on the changed files, the red proof of the failed-save test on main's
# Check it, the "leaving the page" tests with the words held outside the page (they must fail), every web unit test, and
# what the formatter would change.
git fetch -q --depth=40 origin d/width-try-2
cd apps/web || exit 1
FILES=$(git diff --name-only --relative 7be2353d HEAD -- . | grep -E 'tsx?$')
CHECK='src/app/share/[id]/check'
echo "== FILES"; echo "$FILES"
echo "== ESLINT"; npx eslint $FILES
echo "== TSC"; npx tsc --noEmit
echo "== RED: the failed-save test on main's Check it"
for f in check-it parts proof similar; do git show "7be2353d:apps/web/$CHECK/$f.tsx" > "$CHECK/$f.tsx"; done
npx vitest run tests/unit/s05-check.test.ts -t 'a line whose save failed'
for f in check-it parts proof similar; do git show "HEAD:apps/web/$CHECK/$f.tsx" > "$CHECK/$f.tsx"; done
echo "== TEETH: the words held outside the page"
perl -0pi -e 's/const partEdit = useState<PartEdit \| null>\(null\);/const partEdit = useState<PartEdit | null>(() => (globalThis as any).kp ?? null); (globalThis as any).kp = partEdit[0];/' src/app/share/compose.tsx
perl -0pi -e 's/const lines = useState<LineEdits>\(\{\}\);/const lines = useState<LineEdits>(() => (globalThis as any).kl ?? {}); (globalThis as any).kl = lines[0];/; s/const link = useState<LinkBox>\(NO_LINK\);/const link = useState<LinkBox>(() => (globalThis as any).kk ?? NO_LINK); (globalThis as any).kk = link[0];/' "$CHECK/check-it.tsx"
git --no-pager diff --stat -- .
npx vitest run tests/unit/s05-check.test.ts tests/unit/c260-older-draft-read.test.ts -t 'leaving the page drops the words'
git show HEAD:apps/web/src/app/share/compose.tsx > src/app/share/compose.tsx
git show "HEAD:apps/web/$CHECK/check-it.tsx" > "$CHECK/check-it.tsx"
git --no-pager diff --stat -- .
echo "== UNIT"; npx vitest run
echo "== FORMAT"; npx prettier --write $FILES; git --no-pager diff -- .
echo "== END"
exit 0
