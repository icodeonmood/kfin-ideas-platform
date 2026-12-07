#!/usr/bin/env sh
# Lists what is left of the old Spark mark. Read-only: it changes nothing.
# Run from the repo root:   sh 1pc-logo-handoff/checks/find-old-mark.sh [folder]      (default folder: apps/web)
ROOT="${1:-apps/web}"
SKIP="--exclude-dir=node_modules --exclude-dir=.next --exclude-dir=.git --exclude-dir=test-results --exclude-dir=playwright-report"
show() { grep -rnIoE $SKIP "$1" "$ROOT" 2>/dev/null | cut -c1-200; }
count() { show "$1" | wc -l | tr -d ' '; }

echo "1. Old mark drawn inline: one of its two rings. Expect 0."
show "cx=[\"'{]52[\"'}] cy=[\"'{]58[\"'}]"
echo "   found: $(count "cx=[\"'{]52[\"'}] cy=[\"'{]58[\"'}]")"

echo "2. Old logo files still referenced. Expect 0."
show "spark-mark[a-z-]*\.svg|email-mark-white(@2x)?\.png"
echo "   found: $(count "spark-mark[a-z-]*\.svg|email-mark-white(@2x)?\.png")"

echo "3. Old logo files still on disk. Expect none."
find "$ROOT" \( -name 'spark-mark*' -o -name 'email-mark-white*' \) -not -path '*/node_modules/*' -not -path '*/.next/*' 2>/dev/null

echo "4. The slash the old mark and the small spark icon share. After the swap, every line here is the icon, which stays."
show "34,236 146\.9,27\.2 169\.1,40\.8"
echo "   found: $(count "34,236 146\.9,27\.2 169\.1,40\.8")  (the canvas has 9 of the icon)"

echo "5. Old description of the landing figure. Expect 0."
show "two circles joined by a spark"
echo "   found: $(count "two circles joined by a spark")"
