"""Detects personal data. This runs before logging, routing or any other use of a question."""

import re

_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_MONEY = re.compile(
    rf"(?:₹|\brs\b\.?|\binr\b|\brupees\b)\s*{_NUMBER}"
    rf"|(?<![\d,]){_NUMBER}\s*(?:rs\b|inr\b|rupees\b|lakhs?\b|crores?\b)"
)

# Words allowed between a label and its value, as in "my OTP number is 1234".
_LINK = r"(?:[\s:=#.-]|\b(?:is|was|no|num|number|code|card|the|my|id)\b)*"
_SECRET = r"\b(?:otp|one[\s-]?time[\s-]?password|passcode|password|m?pin|cvv)\b"  # noqa: S105
_ACCOUNT = r"(?:\ba/c|\b(?:ac|acct|account|folio|aadhaar|aadhar|adhaar|uid)\b)"
_EMAIL_HOSTS = r"(?:gmail|googlemail|yahoo|ymail|hotmail|outlook|live|icloud|rediffmail|proton\w*)"

_PERSONAL_DATA = [
    re.compile(pattern)
    for pattern in (
        # PAN. The lookahead stops "about 1000 a month" from matching.
        r"\b[a-z]{5}[\s-]?\d{4}[\s-]?(?![ai]\s+[a-z])[a-z]\b",
        # Aadhaar
        r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)",
        # Phone: Indian mobile, then any number with a country code
        r"(?<!\d)(?:\+?\s?91[\s-]?|0)?[6-9](?:[\s-]?\d){9}(?!\d)",
        r"\+\s?\d(?:[\s()-]*\d){7,}",
        # Email or UPI address, then written-out email
        r"[\w.+-]+\s?@\s?\w+",
        r"\w\s*(?:[(\[]at[)\]]|\bat\b)\s*[\w-]+\s*(?:[(\[]dot[)\]]|\bdot\b)\s*[a-z]{2,}",
        rf"\w\s*(?:[(\[]at[)\]]|\bat\b)\s*{_EMAIL_HOSTS}\b",
        # OTP, PIN or similar, with its digits on either side
        rf"{_SECRET}{_LINK}\d(?:[\s-]?\d){{2,7}}\b",
        rf"\b\d(?:[\s-]?\d){{3,7}}\s+(?:is\s+)?(?:my\s+|the\s+)?{_SECRET}",
        # OTP with other words before the digits, as in "OTP came 1234"
        rf"{_SECRET}(?:\W+[^\W\d]+){{1,4}}\W+\d(?:[\s-]?\d){{3,7}}\b",
        # Labelled account or folio number
        rf"{_ACCOUNT}{_LINK}\d(?:[\s/-]?\d){{3,}}",
        # Any other long number
        r"\d{9,}",
    )
]


def has_personal_data(normalised: str) -> bool:
    """Check a question that has been through text.normalise."""
    text = _MONEY.sub(" money ", normalised)
    return any(pattern.search(text) for pattern in _PERSONAL_DATA)
