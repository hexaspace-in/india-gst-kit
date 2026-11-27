"""GSTIN validation: format, state code, check digit, and optional state match."""
import re
from typing import Optional

from .states import STATE_CODES

GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
# 4th character of a PAN: the type of holder
PAN_HOLDER_TYPES = {"A": "Association of Persons", "B": "Body of Individuals", "C": "Company",
                    "F": "Firm / LLP", "G": "Government agency", "H": "Hindu Undivided Family", "L": "Local authority",
                    "J": "Artificial juridical person", "P": "Individual", "T": "Trust", "K": "Krish (trust)"}


class GSTINError(ValueError):
    """Raised when a GSTIN is invalid. The message is plain enough to show to a user."""


def clean(gstin: str) -> str:
    """Upper-case and strip spaces."""
    return (gstin or "").strip().upper().replace(" ", "")


def check_digit(first14: str) -> str:
    """Compute the 15th (check) character for the first 14 characters of a GSTIN."""
    total = 0
    for i, ch in enumerate(first14[:14]):
        v = _CHARS.index(ch) * (2 if i % 2 else 1)
        total += v // 36 + v % 36
    return _CHARS[(36 - total % 36) % 36]


def is_valid(gstin: str) -> bool:
    """True if the GSTIN has the right format, a known state code and a correct check digit."""
    try:
        validate(gstin)
        return True
    except GSTINError:
        return False


def validate(gstin: str, state: Optional[str] = None) -> str:
    """Validate a GSTIN and return it cleaned.

    If ``state`` (a state name) is given, the GSTIN's state must match it, because the
    CGST/SGST vs IGST split depends on the place of supply.
    """
    g = clean(gstin)
    if not GSTIN_RE.match(g) or g[:2] not in STATE_CODES:
        raise GSTINError("Not a valid GSTIN (15 characters, e.g. 27AAPFU0939F1ZV)")
    if g[5] not in PAN_HOLDER_TYPES or g[7:11] == "0000":
        raise GSTINError("Not a valid GSTIN: the PAN inside it is not valid")
    if check_digit(g) != g[14]:
        raise GSTINError("GSTIN fails the check digit; please re-check it")
    if state is not None:
        gst_state = STATE_CODES[g[:2]]
        if state.strip().lower() != gst_state.lower():
            raise GSTINError(f"GSTIN is registered in {gst_state}, not {state}")
    return g


def state_of(gstin: str) -> str:
    """Return the state name a valid GSTIN is registered in."""
    return STATE_CODES[validate(gstin)[:2]]


def holder_type(gstin: str) -> str:
    """What kind of taxpayer holds the GSTIN, from the PAN inside it, e.g. "Company" or "Individual"."""
    return PAN_HOLDER_TYPES[validate(gstin)[5]]


def pan_of(gstin: str) -> str:
    """Return the 10-character PAN embedded in a valid GSTIN."""
    return validate(gstin)[2:12]
