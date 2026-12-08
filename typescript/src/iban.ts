/**
 * IBAN validator for PayLite.
 * Requirements: sut/SPEC.md, section 2 ("IBAN validation").
 *
 * The checks run in a fixed order and the first failure wins:
 *   1. normalize  - spaces are ignored, letters are case-insensitive
 *   2. EMPTY
 *   3. INVALID_CHARACTERS
 *   4. UNSUPPORTED_COUNTRY, then WRONG_LENGTH
 *   5. CHECKSUM_FAILED (ISO 7064 MOD 97-10)
 */

export type IbanErrorReason =
  | 'EMPTY'
  | 'INVALID_CHARACTERS'
  | 'UNSUPPORTED_COUNTRY'
  | 'WRONG_LENGTH'
  | 'CHECKSUM_FAILED';

/**
 * Discriminated union: `valid` tells TypeScript which shape it is dealing with.
 * After `if (result.valid)`, `result.iban` is a `string`; otherwise it is `null`.
 */
export type IbanResult =
  | { valid: true; iban: string; country: string; reason: null }
  | { valid: false; iban: null; country: null; reason: IbanErrorReason };

/** Supported countries and their exact IBAN lengths. */
export const IBAN_LENGTHS: ReadonlyMap<string, number> = new Map([
  ['PL', 28],
  ['DE', 22],
  ['GB', 22],
  ['FR', 27],
  ['UA', 29],
  ['NL', 18],
  ['ES', 24],
  ['IT', 27],
  ['CZ', 24],
  ['LT', 20],
]);

export function validateIban(raw: string | null | undefined): IbanResult {
  if (raw == null) {
    return invalid('EMPTY');
  }

  // Only the plain space is ignored. Tabs, line breaks etc. are not letters
  // or digits, so they end up as INVALID_CHARACTERS below.
  const compact = raw.replace(/ /g, '');
  if (compact === '') {
    return invalid('EMPTY');
  }

  // Check the alphabet BEFORE upper-casing. toUpperCase() turns some non-ASCII
  // characters into ASCII letters ('ß' -> 'SS', 'ı' -> 'I'), so checking
  // afterwards would let them through.
  if (!/^[A-Za-z0-9]+$/.test(compact)) {
    return invalid('INVALID_CHARACTERS');
  }

  const iban = compact.toUpperCase();
  const country = iban.slice(0, 2);

  const expectedLength = IBAN_LENGTHS.get(country);
  if (expectedLength === undefined) {
    return invalid('UNSUPPORTED_COUNTRY');
  }
  if (iban.length !== expectedLength) {
    return invalid('WRONG_LENGTH');
  }

  if (!hasValidChecksum(iban)) {
    return invalid('CHECKSUM_FAILED');
  }

  return { valid: true, iban, country, reason: null };
}

function invalid(reason: IbanErrorReason): IbanResult {
  return { valid: false, iban: null, country: null, reason };
}

function hasValidChecksum(iban: string): boolean {
  // Positions 3-4 are the check digits, so they must be digits. Without this
  // guard a letter pair there could pass the MOD 97 test by coincidence.
  if (!/^\d{2}$/.test(iban.slice(2, 4))) {
    return false;
  }
  return mod97(iban) === 1;
}

/**
 * Remainder of the rearranged IBAN divided by 97 (ISO 7064 MOD 97-10).
 *
 * Rearranging: move the first four characters (country + check digits) to the
 * end. Converting: every letter becomes a number, A=10 ... Z=35. The result is
 * one very long integer, up to ~60 digits, which does not fit into a JS number.
 *
 * The trick: (N * 10 + d) mod 97 == ((N mod 97) * 10 + d) mod 97, so instead of
 * building the whole number we read it left to right and keep only the
 * running remainder, which never exceeds 96.
 */
function mod97(iban: string): number {
  const rearranged = iban.slice(4) + iban.slice(0, 4);

  let remainder = 0;
  for (const char of rearranged) {
    const value = parseInt(char, 36); // '0'-'9' -> 0-9, 'A'-'Z' -> 10-35
    const shift = value < 10 ? 10 : 100; // a letter takes two decimal digits
    remainder = (remainder * shift + value) % 97;
  }
  return remainder;
}
