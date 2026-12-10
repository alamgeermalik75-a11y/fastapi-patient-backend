"""Rules for names, phone numbers and passwords, the same as the app's
lib/core/validators.dart. The app checks them first; the server checks them
again so wrong data can't be sent from outside the app."""

import re
from typing import Optional

NAME_MAX = 30
PARENT_NAME_MAX = NAME_MAX * 2 + 1  # first + space + last name
CHILD_NAME_MAX = 40
CHILD_AGE_MIN = 1
CHILD_AGE_MAX = 17
PASSWORD_MIN = 8
PASSWORD_MAX = 64

# Letters of any language (Urdu too), single spaces, ' and -.
# [^\W\d_] = a letter: a word character that is not a digit or underscore.
_NAME = re.compile(r"^[^\W\d_]+(?:[ '\-][^\W\d_]+)*$")
_LETTER = re.compile(r"[^\W\d_]")
_MOBILE = re.compile(r"^03\d{9}$")
_GMAIL_USER = re.compile(r"^[a-z0-9](?:[a-z0-9.]*[a-z0-9])?$")


def clean_name(value: str, label: str, max_len: int) -> str:
    """Trimmed name with single spaces, or ValueError with a clear message."""
    v = re.sub(r"\s+", " ", (value or "").strip())
    if not v:
        raise ValueError(f"{label} is required.")
    if re.search(r"\d", v):
        raise ValueError(f"{label} cannot contain numbers.")
    if not _NAME.match(v):
        raise ValueError(f"{label} can only contain letters, spaces, ' and -.")
    if len(_LETTER.findall(v)) < 2:
        raise ValueError(f"{label} must be at least 2 letters.")
    if len(v) > max_len:
        raise ValueError(f"{label} can be at most {max_len} characters.")
    return v


def normalize_phone(value: Optional[str]) -> Optional[str]:
    """03001234567 / +923001234567 / 923001234567 -> 03001234567,
    or None if it isn't a valid Pakistani mobile number."""
    v = re.sub(r"[\s\-()]", "", value or "")
    if v.startswith("+92"):
        v = "0" + v[3:]
    elif v.startswith("92") and len(v) == 12:
        v = "0" + v[2:]
    return v if _MOBILE.match(v) else None


def clean_phone(value: str) -> str:
    phone = normalize_phone(value)
    if phone is None:
        raise ValueError("Enter a valid mobile number, e.g. 03001234567 (11 digits).")
    return phone


def check_password(value: str) -> str:
    if re.search(r"\s", value):
        raise ValueError("Password cannot contain spaces.")
    if len(value) < PASSWORD_MIN:
        raise ValueError(f"Password must be at least {PASSWORD_MIN} characters long.")
    if len(value) > PASSWORD_MAX:
        raise ValueError(f"Password can be at most {PASSWORD_MAX} characters.")
    if not re.search(r"[A-Za-z]", value):
        raise ValueError("Password must contain at least one letter.")
    if not re.search(r"\d", value):
        raise ValueError("Password must contain at least one number.")
    return value


def clean_gmail(value: str) -> str:
    """New accounts: a complete Gmail address (Gmail's own username rules:
    6-30 letters, numbers or dots, no dot at the start/end or two in a row)."""
    email = (value or "").strip().lower()
    user, sep, domain = email.rpartition("@")
    if not sep or not user:
        raise ValueError("Please enter your full Gmail, e.g. name@gmail.com")
    if domain != "gmail.com":
        raise ValueError(f"Only Gmail is allowed. Did you mean {user}@gmail.com?")
    if not 6 <= len(user) <= 30:
        raise ValueError("The part before @gmail.com must be 6 to 30 characters.")
    if not _GMAIL_USER.match(user) or ".." in user:
        raise ValueError("Use only letters, numbers and dots before @gmail.com.")
    return email
