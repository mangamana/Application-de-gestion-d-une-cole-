"""Paramètres de l'établissement et modes de paiement."""

from __future__ import annotations

import base64
import binascii
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config.constants import (
    AUDIT_SETTINGS_UPDATE,
    DEFAULT_APP_SETTINGS,
    RECEIPT_PREFIX,
    SETTING_RECEIPT_PREFIX,
    SETTING_SCHOOL_ADDRESS,
    SETTING_SCHOOL_EMAIL,
    SETTING_SCHOOL_LOGO,
    SETTING_SCHOOL_LOGO_DATA,
    SETTING_SCHOOL_NAME,
    SETTING_SCHOOL_PHONE,
)
from app.config.settings import Settings
from app.database.database import Database
from app.exceptions import ValidationError
from app.models import AppSetting, PaymentMethod
from app.services.audit_service import log_action
from app.services.permissions import PERM_SETTINGS, CurrentUser, require_permission
from app.utils.validators import optional_text, require_text

logger = logging.getLogger(__name__)

LOGO_EXTENSIONS = {".png", ".jpg", ".jpeg"}


@dataclass(frozen=True)
class SchoolInfo:
    name: str
    address: str
    phone: str
    email: str
    logo_path: Path | None


def read_setting(session: Session, key: str) -> str:
    value = session.scalar(select(AppSetting.value).where(AppSetting.key == key))
    return value if value is not None else DEFAULT_APP_SETTINGS.get(key, "")


def _write_setting(session: Session, key: str, value: str | None) -> None:
    setting = session.get(AppSetting, key)
    if setting is None:
        session.add(AppSetting(key=key, value=value or ""))
    else:
        setting.value = value or ""


class SettingsService:
    def __init__(self, database: Database, settings: Settings) -> None:
        self._db = database
        self._settings = settings

    def school_info(self, session: Session | None = None) -> SchoolInfo:
        if session is not None:
            return self._school_info(session)
        with self._db.session_scope() as s:
            return self._school_info(s)

    def _school_info(self, session: Session) -> SchoolInfo:
        logo_name = read_setting(session, SETTING_SCHOOL_LOGO)
        logo = self._settings.data_dir / logo_name if logo_name else None
        return SchoolInfo(
            name=read_setting(session, SETTING_SCHOOL_NAME),
            address=read_setting(session, SETTING_SCHOOL_ADDRESS),
            phone=read_setting(session, SETTING_SCHOOL_PHONE),
            email=read_setting(session, SETTING_SCHOOL_EMAIL),
            logo_path=logo if logo and logo.exists() else None,
        )

    def sync_logo(self) -> None:
        """Garde le fichier du logo et sa copie en base cohérents.

        * fichier absent mais copie en base (sauvegarde restaurée, nouveau poste) : le fichier est recréé ;
        * fichier présent sans copie en base (installation antérieure) : la copie est enregistrée.
        """
        with self._db.session_scope() as session:
            name = read_setting(session, SETTING_SCHOOL_LOGO)
            data = read_setting(session, SETTING_SCHOOL_LOGO_DATA)
            if not name:
                return
            path = self._settings.data_dir / name
            if not path.exists() and data:
                try:
                    self._settings.data_dir.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(base64.b64decode(data))
                    logger.info("Logo recréé depuis la base : %s", path)
                except (binascii.Error, OSError):
                    logger.exception("Impossible de recréer le logo")
            elif path.exists() and not data:
                _write_setting(session, SETTING_SCHOOL_LOGO_DATA, base64.b64encode(path.read_bytes()).decode("ascii"))

    def receipt_prefix(self, session: Session) -> str:
        return (read_setting(session, SETTING_RECEIPT_PREFIX) or RECEIPT_PREFIX).strip().upper()

    def update_school_info(
        self, actor: CurrentUser, name: str, address: str, phone: str, email: str,
        logo_source: Path | None = None, remove_logo: bool = False,
    ) -> SchoolInfo:
        require_permission(actor, PERM_SETTINGS)
        values = {
            SETTING_SCHOOL_NAME: require_text(name, "Nom de l'établissement", 150),
            SETTING_SCHOOL_ADDRESS: optional_text(address, "Adresse", 255),
            SETTING_SCHOOL_PHONE: optional_text(phone, "Téléphone", 100),
            SETTING_SCHOOL_EMAIL: optional_text(email, "E-mail", 150),
        }
        if logo_source is not None:
            source = Path(logo_source)
            if source.suffix.lower() not in LOGO_EXTENSIONS or not source.is_file():
                raise ValidationError("Le logo doit être une image PNG ou JPG existante.")
            target_name = f"logo{source.suffix.lower()}"
            self._settings.data_dir.mkdir(parents=True, exist_ok=True)
            target = self._settings.data_dir / target_name
            if source.resolve() != target.resolve():  # le logo déjà installé peut être choisi à nouveau
                shutil.copyfile(source, target)
            values[SETTING_SCHOOL_LOGO] = target_name
            values[SETTING_SCHOOL_LOGO_DATA] = base64.b64encode(target.read_bytes()).decode("ascii")
        elif remove_logo:
            values[SETTING_SCHOOL_LOGO] = ""
            values[SETTING_SCHOOL_LOGO_DATA] = ""
        with self._db.session_scope() as session:
            for key, value in values.items():
                _write_setting(session, key, value)
            log_action(session, actor, AUDIT_SETTINGS_UPDATE, "Informations de l'établissement.")
            return self._school_info(session)

    # ------------------------------------------------------------ modes de paiement
    def list_payment_methods(self, active_only: bool = True) -> list[PaymentMethod]:
        stmt = select(PaymentMethod).order_by(PaymentMethod.sort_order, PaymentMethod.name)
        if active_only:
            stmt = stmt.where(PaymentMethod.is_active.is_(True))
        with self._db.session_scope() as session:
            return list(session.scalars(stmt))

    def add_payment_method(self, actor: CurrentUser, name: str) -> PaymentMethod:
        require_permission(actor, PERM_SETTINGS)
        clean = require_text(name, "Mode de paiement", 50)
        with self._db.session_scope() as session:
            existing = session.scalar(
                select(PaymentMethod).where(func.lower(PaymentMethod.name) == clean.lower())
            )
            if existing is not None:
                if existing.is_active:
                    raise ValidationError(f"Le mode de paiement « {clean} » existe déjà.")
                existing.is_active = True
                method = existing
            else:
                order = int(session.scalar(select(func.max(PaymentMethod.sort_order))) or 0) + 1
                method = PaymentMethod(name=clean, sort_order=order, is_active=True)
                session.add(method)
            log_action(session, actor, AUDIT_SETTINGS_UPDATE, f"Mode de paiement ajouté : {clean}.")
            return method

    def set_payment_method_active(self, actor: CurrentUser, method_id: int, active: bool) -> None:
        require_permission(actor, PERM_SETTINGS)
        with self._db.session_scope() as session:
            method = session.get(PaymentMethod, method_id)
            if method is None:
                raise ValidationError("Mode de paiement introuvable.")
            if not active:
                remaining = session.scalar(
                    select(func.count(PaymentMethod.id)).where(
                        PaymentMethod.is_active.is_(True), PaymentMethod.id != method_id
                    )
                )
                if not remaining:
                    raise ValidationError("Au moins un mode de paiement doit rester actif.")
            method.is_active = active
            log_action(
                session, actor, AUDIT_SETTINGS_UPDATE,
                f"Mode de paiement {method.name} {'activé' if active else 'désactivé'}.",
            )
