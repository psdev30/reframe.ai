"""Check sums of money and other large numbers in a finding against its evidence."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_SCALES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "mn": 1e6, "mil": 1e6, "million": 1e6}
_SCALES |= {"b": 1e9, "bn": 1e9, "billion": 1e9, "trillion": 1e12}
_CURRENCIES = {
    "$": "USD", "US": "USD", "U.S": "USD", "AMERICAN": "USD", "\u20ac": "EUR", "EURO": "EUR", "\u00a3": "GBP", "POUND": "GBP", "\u20a9": "KRW", "WON": "KRW",
    "\u00a5": "JPY", "YEN": "JPY", "\u20b9": "INR", "RUPEE": "INR", "RS": "INR", "RMB": "CNY", "YUAN": "CNY",
    "FRANC": "CHF", "C": "CAD", "CA": "CAD", "CANADIAN": "CAD", "A": "AUD", "AU": "AUD", "AUSTRALIAN": "AUD",
    "HK": "HKD", "HONG KONG": "HKD", "S": "SGD", "SINGAPORE": "SGD", "NZ": "NZD", "NEW ZEALAND": "NZD",
}
_CODE = r"USD|EUR|GBP|JPY|INR|CNY|RMB|KRW|CHF|CAD|AUD|HKD|SGD|NZD|MXN|SEK|NOK|DKK|ZAR|BRL"
_NUMBER = r"(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?!\d)"
# "MN" in capitals is left out: it is more often Minnesota.
_SCALE_WORD = r"[\s-]?(?:thousand|million|billion|trillion|mil|(?-i:[Mm]n)|bn)\b"
# The currency before the number, as in "$", "US$", "HK$" or "EUR".
_BEFORE = (
    rf"(?:(?:(?<![A-Za-z])(?P<country>(?-i:(?:US|U\.S\.|HK|AU|NZ)\s?|[A-Z]{{1,3}})))?\$"
    rf"|(?P<symbol>[\u20ac\u00a3\u00a5\u20b9\u20a9\u20bd\u20ba\u20aa\u20b1\u20ab])|\b(?P<code>{_CODE}|Rs\.?)(?:\s|(?=\$|\d))\$?)\s?"
)
# The currency after it, as in "euros", "U.S. dollars" or "CAD".
_AFTER = (
    rf"(?P<sign>\$(?!\s?[\d.]))|[\s-]?\(?(?:(?P<nation>US|U\.S\.|American|Canadian|Australian|Hong\sKong|Singapore|New\sZealand)\s)?"
    rf"(?P<dollars>dollars?)\b|[\s-]?\(?(?P<unit>{_CODE}|euros?|pounds?|yen|won|rupees?|yuan|francs?|pesos?)\b"
)
_AMOUNT_RE = re.compile(
    rf"(?:(?P<before>{_BEFORE})|(?<![\w.,$])(?!(?:401k|403b|457b)\b))(?P<number>{_NUMBER})"
    # "$1.25 M" and "$1.25mm" count only after a currency: "35 mm" is a size.
    rf"(?P<scale>{_SCALE_WORD}|[kmb]\b|(?(before)(?:\s?mm\b|(?-i:\s[KMB])\b)|(?!)))?(?:{_AFTER})?",
    re.IGNORECASE,
)
_DASH_RE = re.compile(r"[-\u2013\u2014]")
_TO_RE = re.compile(r"\s?[-\u2013\u2014]\s?|\sto\s", re.IGNORECASE)
_BETWEEN_RE = re.compile(r"\b(?:between|from)\s$", re.IGNORECASE)
_AND_RE = re.compile(r"\s(?:and|to)\s", re.IGNORECASE)
_OVER_RE = re.compile(r"\b(?:over|more than|at least|exceed(?:s|ed|ing)|upwards? of|above|topp(?:ed|ing))\s$", re.IGNORECASE)
_PLUS_RE = re.compile(r"\+|[\s-]plus\b|\sor more\b", re.IGNORECASE)


@dataclass
class Amount:
    written: str
    start: int
    end: int
    number: float
    step: float  # The size of the last digit given: 0.1 in "8.4".
    scale: float  # 1,000,000 in "8.4 million", or 0 if none is given.
    currency: str  # "USD", another currency, or "" for a number that names none.
    grouped: bool  # Written with commas, as in "10,000".
    at_least: bool  # Written as "over $1M" or "$1M+".

    @property
    def value(self) -> float:
        return self.number * (self.scale or 1)


def plain(text: str) -> str:
    """The text with look-alike characters, such as a full-width "$", made ordinary."""
    return unicodedata.normalize("NFKC", text)


def _currency(match: re.Match[str]) -> str:
    after = match["nation"] or match["unit"] or (match["dollars"] or match["sign"]) and "$"
    before = match["country"] or match["symbol"] or match["code"] or match["before"] and "$"
    # "$10M CAD" is Canadian, and "HK$8 million dollars" is still from Hong Kong.
    name = before if after == "$" and before else after or before or ""
    # "3 CAD trials" is about heart disease and "50 pounds" is a weight, so these need a large sum.
    if name in (match["code"], match["unit"]) and not (match["scale"] or re.search(r"[.,]", match["number"])):
        return ""
    name = re.sub(r"\s+", " ", name).strip(" .").upper()
    if len(name) > 3 and name.endswith("S"):
        name = name[:-1]
    return _CURRENCIES.get(name, name)


def find_amounts(text: str) -> list[Amount]:
    """Every number in the text, with its scale and currency. Pass text through plain() first."""
    found: list[Amount] = []
    for match in _AMOUNT_RE.finditer(text):
        digits = match["number"].replace(",", "")
        whole, _, decimals = digits.partition(".")
        amount = Amount(
            written=match.group(0).strip(" ,"),
            start=match.start(),
            end=match.end(),
            number=float(digits),
            step=10.0 ** -len(decimals) if decimals else 10.0 ** min(len(whole) - len(whole.rstrip("0")), 300),
            scale=_SCALES[match["scale"].strip(" -\t\n").lower()] if match["scale"] else 0,
            currency=_currency(match),
            grouped="," in match["number"],
            at_least=bool(_OVER_RE.search(text[max(0, match.start() - 20) : match.start()]) or _PLUS_RE.match(text, match.end())),
        )
        if found:
            _join_range(text, found[-1], amount)
        found.append(amount)
    return found


def _join_range(text: str, low: Amount, high: Amount) -> None:
    """Give both ends of "$5-10 million" the scale and currency that only one of them states.

    "$2 million and 10 million downloads" and "2024 - $2,750" are not ranges, so a currency is
    shared only across a dash without spaces, or after "between" or "from".
    """
    is_range = _DASH_RE.fullmatch(text, low.end, high.start) or (
        _BETWEEN_RE.search(text[max(0, low.start - 10) : low.start]) and _AND_RE.fullmatch(text, low.end, high.start)
    )
    # In "$5 to $10 million" both ends are clearly money, so only the scale is missing.
    both_money = low.currency and high.currency and _TO_RE.fullmatch(text, low.end, high.start)
    if not (is_range or both_money):
        return
    if high.scale and not low.scale and low.number < high.number:
        low.scale = high.scale
    if low.value < high.value and (high.scale or high.grouped):
        high.currency = high.currency or low.currency
        low.currency = low.currency or high.currency


def quoted_amounts(text: str) -> list[tuple[float, str]]:
    """Every number in a piece of evidence, with its currency ("" if it names none)."""
    return [(amount.value, amount.currency) for amount in find_amounts(plain(text))]


def is_proven(amount: Amount, proven: list[tuple[float, str]]) -> bool:
    """True if the evidence gives this amount, allowing for rounding.

    "$8.4M" matches 8,410,000, but rounding may never move a sum by more than 5%. "Over $1M" also
    matches up to half as much again. Only dollars prove dollars. A number that names no currency,
    such as "10 million", may match any number.
    """
    for number, currency in proven:
        if amount.currency and amount.currency != currency:
            continue
        gap = abs(amount.value - number)
        if amount.at_least:
            if amount.value <= number <= 1.5 * amount.value:
                return True
        elif gap == 0 or (gap < amount.step * (amount.scale or 1) and gap <= 0.05 * number):
            return True
    return False


def needs_proof(amount: Amount) -> bool:
    """True for money and large numbers. Years, book counts and the like are left alone."""
    return bool(amount.currency or amount.scale or amount.grouped)


def unsupported_amounts(text: str, proven: list[tuple[float, str]]) -> list[str]:
    """The amounts in the text that the evidence does not give, as written."""
    return [a.written for a in find_amounts(plain(text)) if needs_proof(a) and not is_proven(a, proven)]
