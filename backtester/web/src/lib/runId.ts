// The alphabet and length of `adapters/storage/ulid.py` `is_run_id` (plan 1.11).
const ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

/** 26 characters of Crockford base32, upper case: the only IDs the UI sends to the API (AC-42). */
export function isRunId(s: string): boolean {
  if (s.length !== 26) return false;
  for (const c of s) if (!ALPHABET.includes(c)) return false;
  return true;
}
