"""Exceptions métier. Leur message est destiné à être affiché à l'utilisateur."""

from __future__ import annotations


class AppError(Exception):
    """Erreur prévue (saisie invalide, règle métier…), affichable telle quelle."""


class ValidationError(AppError):
    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


class NotFoundError(AppError):
    pass


class PermissionDeniedError(AppError):
    pass


class AuthenticationError(AppError):
    pass


class BusinessRuleError(AppError):
    pass


class PossibleDuplicateError(BusinessRuleError):
    """Un élève semblable existe déjà : l'enregistrement demande une confirmation explicite."""

    def __init__(self, message: str, duplicates: list) -> None:
        super().__init__(message)
        self.duplicates = duplicates
