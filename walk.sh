#!/usr/bin/env bash
# Throwaway, never lands: runs in apps/web. The assistant is off for walk 1, on for the others.
part() { echo "== $1"; WALK_PART="$2" npx playwright test -c journeys/walk.config.ts -g "$1" --workers "$3"; }
part "SWITCH OFF" off 1 || exit 1
part "OFF (desk|phone|names|bar)" 1off 4
part "SWITCH ON" on 1 || exit 1
part "ON " 2on 4
echo "== RESULTS"
sort -s -k2,2 test-results/journeys/shots/results.txt
echo "== FAULTS"
grep -c '^FAULT' test-results/journeys/shots/results.txt || true
! grep -q '^FAULT' test-results/journeys/shots/results.txt
