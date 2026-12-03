"""Identifier validation."""
from __future__ import annotations

import re

_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


def valid_isin(isin: str) -> bool:
    """ISO 6166: 2-letter country, 9 alphanumerics, 1 check digit (Luhn over the letters expanded to numbers).

    Catches the typos that otherwise create a second, wrong investment.
    """
    s = isin.strip().upper()
    if not _ISIN.match(s):
        return False
    digits = "".join(str(int(c, 36)) for c in s)          # A=10 ... Z=35
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            d = d - 9 if d > 9 else d
        total += d
    return total % 10 == 0
