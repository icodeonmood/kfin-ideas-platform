/**
 * BLD-A258: a run-unique word for test idea titles, in place of `Date.now()`. A 13-digit time beside another number
 * can make a run of 13 to 19 digits that passes Luhn, and the card pattern (patterns.yaml `card`, L-HIDE) then blocks
 * the words wherever they are checked. This word holds no digit at all, so no pattern can match it at any length.
 * It is 11 lowercase letters: the time in base 26, 9 letters wide (so a later run's word sorts later, as the digits
 * did), then a counter of this process's calls, 2 letters wide, so calls in the same millisecond still differ (up to
 * 676 of them; a test makes a few in a second).
 * Eleven lowercase letters are narrower than the 13 digits they replace, so no row gets a wider word at 320 or 360.
 */

/** `n` in base 26 written with a to z (a is 0), `width` letters wide. */
function letters(n: number, width: number): string {
  let out = "";
  for (let i = 0; i < width; i += 1) {
    out = String.fromCharCode(97 + (n % 26)) + out;
    n = Math.floor(n / 26);
  }
  return out;
}

let made = 0;

/** A word no other call in this run gives: 11 letters a to z, no digit, no space. */
export function uniqueWord(): string {
  const word = letters(Date.now(), 9) + letters(made % 676, 2);
  made += 1;
  return word;
}
