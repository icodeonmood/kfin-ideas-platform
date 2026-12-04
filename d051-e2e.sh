#!/usr/bin/env bash
# Throwaway (BLD-D051), never lands. Runs in apps/web.
F="e2e/width-change.spec.ts"
P="--project desktop --retries 0"
echo "== SETTLE, FOUR AT ONCE"
npx playwright test e2e/bar-settle.spec.ts -g "SETTLE" $P --repeat-each 24 --workers 4
echo "== FRAMES, ALONE"
npx playwright test e2e/bar-settle.spec.ts -g "FRAMES" $P --workers 1
echo "== D048 TESTS, FOUR AT ONCE"
npx playwright test $F -g "BLD-D048" $P --repeat-each 12 --workers 4
echo "== WHOLE FILE, FOUR AT ONCE"
npx playwright test $F $P --repeat-each 3 --workers 4
echo "== E2E END"
exit 0
