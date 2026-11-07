"""IBAN validation for PayLite.

See SPEC.md, section "IBAN validation", for the required behaviour.
"""

# Country code -> IBAN length (ISO 13616). Only these countries are supported.
COUNTRY_LENGTHS = {
    "PL": 28,
    "DE": 22,
    "GB": 22,
    "FR": 27,
    "UA": 29,
    "NL": 18,
    "ES": 24,
    "IT": 27,
    "CZ": 24,
    "LT": 20,
}

MIN_LENGTH = 15
MAX_LENGTH = 34


def _mod97(text: str) -> int:
    remainder = 0
    for ch in text:
        value = int(ch, 36)  # '0'-'9' -> 0-9, 'A'-'Z' -> 10-35
        for digit in str(value):
            remainder = (remainder * 10 + int(digit)) % 97
    return remainder


def validate(raw: str) -> dict:
    """Return {"valid", "iban", "country", "reason"}."""
    if raw is None or raw.strip() == "":
        return _fail("EMPTY")

    iban = raw.replace(" ", "")

    if not iban.isalnum() or not iban.isascii() or iban != iban.upper():
        return _fail("INVALID_CHARACTERS")

    country = iban[:2]
    if country not in COUNTRY_LENGTHS:
        return _fail("UNSUPPORTED_COUNTRY")

    if not (MIN_LENGTH <= len(iban) <= MAX_LENGTH):
        return _fail("WRONG_LENGTH")

    if not iban[2:4].isdigit():
        return _fail("CHECKSUM_FAILED")

    rearranged = iban[4:] + iban[:4]
    if _mod97(rearranged) != 1:
        return _fail("CHECKSUM_FAILED")

    return {"valid": True, "iban": iban, "country": country, "reason": None}


def _fail(reason: str) -> dict:
    return {"valid": False, "iban": None, "country": None, "reason": reason}
