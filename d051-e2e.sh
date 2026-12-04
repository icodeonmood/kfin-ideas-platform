#!/usr/bin/env bash
# Throwaway (BLD-D051), never lands. Runs in apps/web. OLD_WAIT=1 is the wait as main has it; SLOW holds the page's stream back.
F="e2e/width-change.spec.ts"
python3 -I - <<'PY'
p="e2e/width-change.spec.ts"; s=open(p).read()
a='  await expect(page.locator(".cdock > .phint")).toHaveText('
assert s.count(a)==1
s=s.replace(a,'  if (process.env.OLD_WAIT) return;\n'+a)
b='async function newPerson(page: Page): Promise<string> {\n'
assert s.count(b)==1
s=s.replace(b,b+'''  if (process.env.SLOW)
    await page.route(/\\/api\\/drafts\\/[^/]+\\/stream/, async (route) => {
      await new Promise((r) => setTimeout(r, Number(process.env.SLOW)));
      await route.continue().catch(() => {});
    });
''')
open(p,"w").write(s)
PY
git --no-pager diff -- $F
P="--project desktop --retries 0"
echo "== OLD WAIT, SLOW PAGE (must fail)"
OLD_WAIT=1 SLOW=2500 npx playwright test $F -g "one message on a phone|a long conversation" $P --repeat-each 2
echo "== NEW WAIT, SLOW PAGE (must pass)"
SLOW=2500 npx playwright test $F -g "one message on a phone|a long conversation" $P --repeat-each 2
echo "== BAR"
npx playwright test e2e/bar-height.spec.ts $P --repeat-each 16 --workers 4
echo "== REAL TESTS, NEW WAIT, FOUR AT ONCE"
npx playwright test $F -g "C-TASKBAR on Tell it|one message on a phone|a long conversation" $P --repeat-each 12 --workers 4
echo "== E2E END"
exit 0
