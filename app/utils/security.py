"""Hachage et vérification des mots de passe (bcrypt)."""

from __future__ import annotations

import os

import bcrypt

from app.config.constants import PASSWORD_MAX_BYTES

DEFAULT_BCRYPT_ROUNDS = 12


def _bcrypt_rounds() -> int:
    # SYSGEST_BCRYPT_ROUNDS permet aux tests d'utiliser un coût réduit (min. 4).
    try:
        return max(4, min(31, int(os.environ.get("SYSGEST_BCRYPT_ROUNDS", DEFAULT_BCRYPT_ROUNDS))))
    except ValueError:
        return DEFAULT_BCRYPT_ROUNDS


def hash_password(password: str) -> str:
    if not password:
        raise ValueError("Le mot de passe ne peut pas être vide.")
    encoded = password.encode("utf-8")
    if len(encoded) > PASSWORD_MAX_BYTES:
        raise ValueError(
            f"Le mot de passe est trop long (maximum {PASSWORD_MAX_BYTES} octets)."
        )
    return bcrypt.hashpw(encoded, bcrypt.gensalt(rounds=_bcrypt_rounds())).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        # Hachage corrompu ou mot de passe hors limites : refus sans planter.
        return False
