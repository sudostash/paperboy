"""The kinds of personal data Paperboy recognises in text: a regular expression for each,
and the check that tells the real thing from a look-alike (a card number's check digit,
the social security numbers never issued). Used to list them for review (sensitive.py)
and to redact them as they are found (redact_pdf's kinds)."""
from __future__ import annotations

import re

_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
          r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_DATE = (r"(?:\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2})|\d{4}-\d{2}-\d{2}"
         rf"|\d{{1,2}}(?:st|nd|rd|th)? {_MONTH}\.?,? \d{{4}}"
         rf"|{_MONTH}\.? \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}})")
# Python's look-behind takes only fixed-width text, so each way of writing the label
# is a look-behind of its own: only the date is found, not its label.
_LABELS = ("date of birth", "birth date", "birthdate", "dob", "d.o.b.", "d.o.b", "born",
           "born on")
_DOB = "(?:" + "|".join(f"(?<={re.escape(label + sep)})" for label in _LABELS
                        for sep in (": ", ":", " ", " - ", ", ")) + ")" + _DATE

# kind: (what the review page calls it, pattern)
KINDS: dict[str, tuple[str, str]] = {
    "email": ("Email address", r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "card_number": ("Card number", r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"),
    # In groups of four (as written, or run together), so a word after it isn't taken in.
    "iban": ("IBAN", r"(?<![a-z0-9])[a-z]{2}\d{2}(?: ?[a-z0-9]{4}){2,7}(?: ?[a-z0-9]{1,3})?"
                     r"(?![a-z0-9])"),
    "us_ssn": ("Social security number", r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])"),
    "uk_ni_number": ("National Insurance number",
                     r"(?<![a-z0-9])[a-z]{2} ?\d{2} ?\d{2} ?\d{2} ?[a-d](?![a-z0-9])"),
    "date_of_birth": ("Date of birth", _DOB),
    "phone": ("Phone number",
              r"(?<![\w+])(?:\+\d{1,3}[ .-]?)?(?:\(\d{1,5}\)[ .-]?)?\d{2,5}"
              r"(?:[ .-]\d{2,6}){1,5}(?![\w])|(?<![\w+])(?:\+\d{9,15}|0\d{9,10})(?!\w)"),
}
# How card numbers are printed: a look-alike is likelier among other groups of digits.
_CARD_GROUPS = {(4, 4, 4, 4), (4, 4, 4, 4, 3), (4, 6, 5), (4, 6, 4)}
_DATE_FIRST = re.compile(r"\d{1,2}([.-])\d{1,2}\1\d{4}[ .-]")
_NI_PREFIXES_BANNED = {"BG", "GB", "KN", "NK", "NT", "TN", "ZZ"}


def _digits(text: str) -> str:
    return "".join(c for c in text if c.isdigit())


def _luhn(number: str) -> bool:
    total = 0
    for i, c in enumerate(reversed(number)):
        d = int(c) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def real(kind: str, text: str) -> bool:
    """Whether a pattern's match is the real thing, as far as its own checks tell."""
    if kind not in ("email", "custom") and not text.isascii():
        return False  # "[a-z]" ignoring case also takes the Kelvin sign, dotless i, ...
    if kind == "card_number":
        digits = _digits(text)
        return 13 <= len(digits) <= 19 and _luhn(digits) and len(set(digits)) > 1
    if kind == "iban":
        code = text.replace(" ", "")
        if not (code[:2].isalpha() and code[:2].isupper() and 15 <= len(code) <= 34):
            return False
        moved = (code[4:] + code[:4]).upper()
        return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1
    if kind == "us_ssn":
        area, group, serial = text.split("-")
        return area not in ("000", "666") and area[0] != "9" and group != "00" \
            and serial != "0000"
    if kind == "uk_ni_number":
        code = text.replace(" ", "")
        return code.isupper() and code[:2] not in _NI_PREFIXES_BANNED \
            and code[0] not in "DFIQUV" and code[1] not in "DFIOQUV"
    if kind == "phone":
        digits = _digits(text)
        if not 9 <= len(digits) <= 15:
            return False
        if re.fullmatch(r"\d{1,4}([/.-])\d{1,2}\1\d{1,4}", text):  # a date
            return False
        # A grouped number without a leading +, 0 or bracket is too often an amount, a
        # reference or a range; a plain run of digits is a phone number only after +.
        return text[0] in "+0(" or bool(re.fullmatch(r"\d{3}[ .-]\d{3}[ .-]\d{4}", text))
    return True


def mask(kind: str, text: str) -> str:
    """A finding as the assistant sees it: enough to tell findings apart, not the data."""
    if kind == "email" and "@" in text:
        user, _, domain = text.partition("@")
        return f"{user[:1]}***@{domain[:1]}***{domain[domain.rfind('.'):]}"
    if kind in ("card_number", "iban", "phone"):
        tail = text.replace(" ", "")[-4:]
        return f"***{tail}"
    return text[:1] + "***" if len(text) > 1 else "***"


def _windows(kind: str, text: str) -> list[tuple[int, int]]:
    """Where the real thing is inside a match that isn't it as a whole: a pattern takes in
    what stands next to a number, such as the expiry date after a card's."""
    groups = [m.span() for m in re.finditer(r"[^ -]+", text)]
    found, first = [], 0
    while first < len(groups):
        start = groups[first][0]
        for last in range(len(groups), first, -1):
            end = groups[last - 1][1]
            sizes = tuple(b - a for a, b in groups[first:last])
            if (kind == "iban" or len(sizes) == 1 or sizes in _CARD_GROUPS) \
                    and real(kind, text[start:end]):
                found.append((start, end))
                first = last
                break
        else:
            first += 1
    return found


def spans(kind: str, text: str) -> list[tuple[int, int]]:
    """Where in *text*, a match of *kind*'s pattern, the real thing is (often all of it)."""
    if kind == "phone" and (date := _DATE_FIRST.match(text)):  # not the number's start
        return [(date.end() + a, date.end() + b) for a, b in spans(kind, text[date.end():])]
    if real(kind, text):
        return [(0, len(text))]
    if kind in ("card_number", "iban"):
        return _windows(kind, text)
    if kind == "phone" and text[:1] in ("+", "0", "(") and len(_digits(text)) > 15:
        return [(0, len(text))]  # two numbers, or one and an amount: which isn't known
    return []


# A kind's pattern as it is searched for, with its case ignored whatever the call says.
SEARCHES = {f"(?i:{pattern})": kind for kind, (_, pattern) in KINDS.items()}
PATTERN_OF = {kind: search for search, kind in SEARCHES.items()}
