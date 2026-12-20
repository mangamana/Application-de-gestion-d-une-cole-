"""Validation et normalisation des saisies (formulaires et import)."""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta

from app.config.constants import MIN_PASSWORD_LENGTH, PASSWORD_MAX_BYTES
from app.exceptions import ValidationError

_PHONE_RE = re.compile(r"^\+?\d{8,15}$")
_USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,50}$")
_YEAR_LABEL_RE = re.compile(r"^(\d{4})-(\d{4})$")
_DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y", "%d/%m/%y", "%Y/%m/%d")

_GENDER_MAP = {
    "m": "M",
    "masculin": "M",
    "homme": "M",
    "garcon": "M",
    "garçon": "M",
    "g": "M",
    "h": "M",
    "f": "F",
    "feminin": "F",
    "féminin": "F",
    "femme": "F",
    "fille": "F",
}


def is_blank(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return isinstance(value, str) and not value.strip()


def clean_text(value: object) -> str | None:
    """Supprime les espaces superflus ; chaîne vide → None."""
    if is_blank(value):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = " ".join(str(value).split())
    return text or None


def require_text(value: object, label: str, max_length: int | None = None) -> str:
    text = clean_text(value)
    if text is None:
        raise ValidationError(f"Le champ « {label} » est obligatoire.", field=label)
    if max_length and len(text) > max_length:
        raise ValidationError(
            f"Le champ « {label} » ne doit pas dépasser {max_length} caractères.", field=label
        )
    return text


def optional_text(value: object, label: str, max_length: int | None = None) -> str | None:
    text = clean_text(value)
    if text is not None and max_length and len(text) > max_length:
        raise ValidationError(
            f"Le champ « {label} » ne doit pas dépasser {max_length} caractères.", field=label
        )
    return text


def validate_phone(value: object, label: str = "Téléphone", required: bool = False) -> str | None:
    text = clean_text(value)
    if text is None:
        if required:
            raise ValidationError(f"Le champ « {label} » est obligatoire.", field=label)
        return None
    cleaned = re.sub(r"[\s.\-()/]", "", text)
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]
    if not _PHONE_RE.match(cleaned):
        raise ValidationError(
            f"Le numéro « {text} » ({label}) est invalide : 8 à 15 chiffres attendus.",
            field=label,
        )
    return cleaned


def parse_date(value: object, label: str = "Date", required: bool = False) -> date | None:
    """Accepte date, datetime, Timestamp pandas, numéro de série Excel ou texte."""
    if is_blank(value):
        if required:
            raise ValidationError(f"Le champ « {label} » est obligatoire.", field=label)
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if hasattr(value, "to_pydatetime"):  # pandas.Timestamp
        return value.to_pydatetime().date()
    if isinstance(value, (int, float)):
        serial = float(value)
        if 1 <= serial < 100000:
            return date(1899, 12, 30) + timedelta(days=int(serial))
    text = str(value).strip()
    # « 2012-05-14 00:00:00 » (datetime converti en texte)
    text = text.split(" ")[0] if re.match(r"^\d{4}-\d{2}-\d{2} ", text) else text
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValidationError(
        f"La date « {text} » ({label}) est invalide. Format attendu : JJ/MM/AAAA.", field=label
    )


def validate_birth_date(value: object) -> date | None:
    birth = parse_date(value, "Date de naissance")
    if birth is None:
        return None
    if birth > date.today():
        raise ValidationError("La date de naissance ne peut pas être dans le futur.")
    if birth.year < 1940:
        raise ValidationError("La date de naissance est invalide (année trop ancienne).")
    return birth


def parse_amount(value: object, label: str = "Montant") -> int:
    """Montant entier strictement positif (FCFA)."""
    if is_blank(value):
        raise ValidationError(f"Le champ « {label} » est obligatoire.", field=label)
    if isinstance(value, bool):
        raise ValidationError(f"Le {label.lower()} est invalide.", field=label)
    if isinstance(value, int):
        amount = value
    elif isinstance(value, float):
        if not value.is_integer():
            raise ValidationError(f"Le {label.lower()} doit être un nombre entier.", field=label)
        amount = int(value)
    else:
        text = re.sub(r"(?i)f\s*cfa|cfa|f$", "", str(value))
        text = re.sub(r"[\s  .,]", "", text)
        if not text.lstrip("-").isdigit():
            raise ValidationError(
                f"Le {label.lower()} « {value} » est invalide : saisissez un nombre entier.",
                field=label,
            )
        amount = int(text)
    if amount <= 0:
        raise ValidationError(f"Le {label.lower()} doit être supérieur à 0.", field=label)
    return amount


def validate_gender(value: object, required: bool = False) -> str | None:
    text = clean_text(value)
    if text is None:
        if required:
            raise ValidationError("Le sexe est obligatoire.", field="Sexe")
        return None
    gender = _GENDER_MAP.get(text.lower())
    if gender is None:
        raise ValidationError(f"Sexe « {text} » invalide : utilisez M ou F.", field="Sexe")
    return gender


def validate_school_year_label(value: object) -> str:
    label = require_text(value, "Année scolaire")
    match = _YEAR_LABEL_RE.match(label)
    if not match or int(match.group(2)) != int(match.group(1)) + 1:
        raise ValidationError(
            "Le libellé de l'année scolaire doit être au format AAAA-AAAA (ex. 2026-2027)."
        )
    return label


def validate_username(value: object) -> str:
    username = require_text(value, "Nom d'utilisateur").lower()
    if not _USERNAME_RE.match(username):
        raise ValidationError(
            "Le nom d'utilisateur doit contenir 3 à 50 caractères : "
            "lettres minuscules, chiffres, point, tiret ou tiret bas."
        )
    return username


def validate_new_password(password: str, confirmation: str | None = None) -> str:
    if not password or len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationError(
            f"Le mot de passe doit contenir au moins {MIN_PASSWORD_LENGTH} caractères."
        )
    if len(password.encode("utf-8")) > PASSWORD_MAX_BYTES:
        raise ValidationError("Le mot de passe est trop long.")
    if password.strip() != password:
        raise ValidationError("Le mot de passe ne doit pas commencer ou finir par un espace.")
    if confirmation is not None and confirmation != password:
        raise ValidationError("Les deux mots de passe ne correspondent pas.")
    return password
