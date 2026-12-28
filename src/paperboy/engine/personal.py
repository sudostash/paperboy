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

# kind: (what the review page calls it, pattern). A card, phone or IBAN pattern takes in the
# whole run of digits or groups a number stands in, a date or an amount beside it too:
# spans() finds the numbers inside. (Taking only what looks like one number would start at
# the first digit, and miss the number after a date.)
KINDS: dict[str, tuple[str, str]] = {
    "email": ("Email address", r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "card_number": ("Card number", r"(?<!\d)(?=(?:\d[ -]?){12}\d)\d+(?:[ -]\d+)*"),
    "iban": ("IBAN", r"(?<![a-z0-9])[a-z]{2}\d{2}[a-z0-9]*(?: [a-z0-9]+)*"),
    "us_ssn": ("Social security number", r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])"),
    "uk_ni_number": ("National Insurance number",
                     r"(?<![a-z0-9])[a-z]{2} ?\d{2} ?\d{2} ?\d{2} ?[a-d](?![a-z0-9])"),
    "date_of_birth": ("Date of birth", _DOB),
    "phone": ("Phone number",
              r"(?<![\w+])(?=(?:[^\w\n]{0,3}\d){9})[+(]{0,2}\d+"
              r"(?:[ .-][+(]{0,2}\d+|\)[ .-]?\d+|\(\d+)*(?!\w)"),
}
# How card numbers are printed, or (all ones) spaced out letter by letter: other groups of
# digits that pass the check are likelier references and amounts.
_CARD_GROUPS = {(4, 4, 4, 4), (4, 4, 4, 4, 1), (4, 4, 4, 4, 2), (4, 4, 4, 4, 3), (4, 6, 5),
                (4, 6, 4), (4, 4, 5), (4, 4, 4, 3), (8, 8), (6, 13)}
# In groups of four (as written, or run together), so a word after it isn't taken in.
_IBAN = re.compile(r"[A-Z]{2}\d{2}(?: ?[A-Za-z0-9]{4}){2,7}(?: ?[A-Za-z0-9]{1,3})?")
_PHONE = re.compile(r"\(?\+\d.*|\(?\d{1,5}\)?(?:[ .-]?\(?\d{2,6}\)?){1,5}|0\d{9,10}")
_US_PHONE = re.compile(r"\d{3}[ .-]\d{3}[ .-]\d{4}")
# A date beside a number, on its own (not the start of 01-12-2034-5678).
_DAY = re.compile(r"(?<![\w.+(-])(?:\d{1,2}([.-])\d{1,2}\1(?:19|20)\d\d|(?:19|20)\d\d-\d\d-\d\d)"
                  r"(?![\w]|[.)-]\d)")
_PHONE_DIGITS = {"1": 11, "44": 12}      # how many a number has after +, where that's fixed
_MOST_DIGITS = 15                        # in any phone number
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


def _card_windows(text: str, groups: list[tuple[int, int]]):
    """Each run of groups (first, last + 1) that is a card number, printed as one."""
    if all(b - a == 1 for a, b in groups) and real("card_number", text):
        yield 0, len(groups)                       # spaced out letter by letter
        return
    for first in range(len(groups)):
        sizes: tuple = ()
        for last in range(first, min(first + 5, len(groups))):
            a, b = groups[last]
            sizes += (b - a,)
            if sum(sizes) > 19:
                break
            if (len(sizes) == 1 or sizes in _CARD_GROUPS) \
                    and real("card_number", text[groups[first][0]:b]):
                yield first, last + 1


def _iban_windows(text: str, groups: list[tuple[int, int]]):
    for first in range(len(groups)):
        start = groups[first][0]
        if not re.match(r"[A-Z]{2}\d\d", text[start:start + 4]):
            continue
        for last in range(first, min(first + 9, len(groups))):
            part = text[start:groups[last][1]]
            if len(part) <= 42 and _IBAN.fullmatch(part) and real("iban", part):
                yield first, last + 1


def _most_digits(text: str, start: int, end: int) -> int:
    """How many digits the phone number starting with the group text[start:end] can have,
    as far as its start tells."""
    head = text[start:end]
    if "+" in head:
        code = _digits(text[start:start + 6])
        for country, n in _PHONE_DIGITS.items():
            if code.startswith(country):           # +44 (0)161 496 0000 has one more
                return n + ("(0)" in text[start:start + 8])
        return _MOST_DIGITS
    return _MOST_DIGITS if head.startswith("00") else 11


def _phone_windows(text: str, groups: list[tuple[int, int]]):
    """Each run of groups that is a phone number. Where one ends among other numbers isn't
    always known: the longest it can be is taken, so none of it is left."""
    dates = [m.span() for m in _DAY.finditer(text)]
    dated, d = [], 0                               # whether each group is part of a date
    for a, _ in groups:
        while d < len(dates) and dates[d][1] <= a:
            d += 1
        dated.append(d < len(dates) and dates[d][0] <= a)
    if not dates and real("phone", text) and _PHONE.fullmatch(text) and not (
            "+" in text[:2] and len(_digits(text)) > _most_digits(text, *groups[0])):
        yield 0, len(groups)                       # nothing else beside it
        return
    for first, (start, end) in enumerate(groups):
        head = text[start:end]
        cents = first and end - start == 2 and text[start - 1] == "." \
            and text[groups[first - 1][0]] not in "+0("
        if dated[first] or cents or head.startswith("000"):
            continue
        fits, digits = [], 0                       # (its digits, its last group + 1)
        for last in range(first, min(first + 9, len(groups))):
            if dated[last]:
                break
            digits += len(_digits(text[groups[last][0]:groups[last][1]]))
            if digits > _MOST_DIGITS:
                break
            part = text[start:groups[last][1]]
            if _US_PHONE.fullmatch(part):
                yield first, last + 1
            elif _PHONE.fullmatch(part) and real("phone", part):
                fits.append((digits, last + 1))
        if not fits:
            continue
        most = _most_digits(text, start, end)
        yield first, next((last for n, last in reversed(fits) if n <= most), fits[-1][1])


_INSIDE = {"card_number": (_card_windows, re.compile(r"\d+")),
           "iban": (_iban_windows, re.compile(r"[A-Za-z0-9]+")),
           "phone": (_phone_windows, re.compile(r"\(?\+?\(?\d+"))}


def spans(kind: str, text: str) -> list[tuple[int, int]]:
    """Where in *text*, a match of *kind*'s pattern, the real thing is: often all of it,
    but beside other numbers one or more parts of it. Where two readings overlap, both
    are taken."""
    if kind not in _INSIDE:
        return [(0, len(text))] if real(kind, text) else []
    if not text.isascii():
        return []
    windows, group = _INSIDE[kind]
    groups = [m.span() for m in group.finditer(text)]
    found = list(windows(text, groups))
    taken = [0] * len(groups)
    for first, last in found:
        for i in range(first, last):
            taken[i] += 1
    out: list[tuple[int, int]] = []
    for first, last in found:
        if all(taken[i] > 1 for i in range(first, last)):   # others cover it
            for i in range(first, last):
                taken[i] -= 1
            continue
        start, end = groups[first][0], groups[last - 1][1]
        if out and start < out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((start, end))
    return out


# A kind's pattern as it is searched for, with its case ignored whatever the call says.
SEARCHES = {f"(?i:{pattern})": kind for kind, (_, pattern) in KINDS.items()}
PATTERN_OF = {kind: search for search, kind in SEARCHES.items()}
