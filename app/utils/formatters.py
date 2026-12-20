"""Mise en forme des montants, dates et tailles pour l'affichage."""

from __future__ import annotations

from datetime import date, datetime

from app.config.constants import CURRENCY, DATE_FORMAT, DATETIME_FORMAT

THIN_SPACE = " "


def format_number(value: int | None, sep: str = THIN_SPACE) -> str:
    number = int(value or 0)
    grouped = f"{abs(number):,}".replace(",", sep)
    return f"-{grouped}" if number < 0 else grouped


def format_money(amount: int | None, currency: str = CURRENCY, sep: str = THIN_SPACE) -> str:
    """150000 → '150 000 FCFA'. ``sep=' '`` pour les PDF (police sans espace fine)."""
    return f"{format_number(amount, sep)} {currency}".strip()


def format_date(value: date | datetime | None) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime(DATETIME_FORMAT)
    return value.strftime(DATE_FORMAT)


def format_file_size(size_bytes: int) -> str:
    size = float(size_bytes)
    if size < 1024:
        return f"{size:.0f} o"
    for unit in ("Ko", "Mo"):
        size /= 1024
        if size < 1024:
            return f"{size:.1f} {unit}"
    return f"{size / 1024:.1f} Go"


# ---------------------------------------------------------------------------
# Montant en lettres (français, orthographe traditionnelle)
# ---------------------------------------------------------------------------
_UNITS = (
    "zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf",
    "dix", "onze", "douze", "treize", "quatorze", "quinze", "seize",
)
_TENS = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _below_100(n: int, final: bool = True) -> str:
    if n < 17:
        return _UNITS[n]
    if n < 20:
        return "dix-" + _UNITS[n - 10]
    tens, unit = divmod(n, 10)
    if tens == 7:
        return "soixante et onze" if n == 71 else "soixante-" + _below_100(n - 60)
    if tens == 8:
        if unit == 0:
            return "quatre-vingts" if final else "quatre-vingt"
        return "quatre-vingt-" + _UNITS[unit]
    if tens == 9:
        return "quatre-vingt-" + _below_100(n - 80)
    word = _TENS[tens]
    if unit == 0:
        return word
    if unit == 1:
        return f"{word} et un"
    return f"{word}-{_UNITS[unit]}"


def _below_1000(n: int, final: bool = True) -> str:
    hundreds, rest = divmod(n, 100)
    if hundreds == 0:
        return _below_100(rest, final)
    prefix = "cent" if hundreds == 1 else f"{_UNITS[hundreds]} cent"
    if rest == 0:
        return prefix + ("s" if hundreds > 1 and final else "")
    return f"{prefix} {_below_100(rest, final)}"


def amount_to_words_fr(amount: int) -> str:
    """150000 → 'cent cinquante mille'."""
    n = int(amount)
    if n < 0:
        return "moins " + amount_to_words_fr(-n)
    if n == 0:
        return _UNITS[0]
    parts: list[str] = []
    billions, n = divmod(n, 1_000_000_000)
    millions, n = divmod(n, 1_000_000)
    thousands, units = divmod(n, 1000)
    if billions:
        word = _below_1000(billions)
        parts.append(f"{word} milliard{'s' if billions > 1 else ''}")
    if millions:
        word = _below_1000(millions)
        parts.append(f"{word} million{'s' if millions > 1 else ''}")
    if thousands:
        parts.append("mille" if thousands == 1 else f"{_below_1000(thousands, final=False)} mille")
    if units:
        parts.append(_below_1000(units))
    return " ".join(parts)


def safe_filename(text: str, fallback: str = "fichier") -> str:
    """Nom de fichier sûr sous Windows : accents convertis (« 6ème A » → « 6eme_A »)."""
    import re
    import unicodedata

    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9_-]+", "_", plain).strip("_") or fallback
