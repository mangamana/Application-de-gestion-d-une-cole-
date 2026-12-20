"""Configuration des chemins et de l'environnement d'exécution.

Le dossier racine (``base_dir``) contient les dossiers de données :
``data/``, ``receipts/``, ``exports/``, ``backups/`` et ``logs/``.

* En développement : racine du projet (dossier parent de ``app/``).
* En exécutable PyInstaller : dossier contenant ``SYSGEST-SCOL.exe``.

Variables d'environnement reconnues :

* ``SYSGEST_HOME``    : remplace le dossier racine des données ;
* ``SYSGEST_DB_PATH`` : chemin explicite du fichier SQLite.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sqlalchemy.engine import URL

DB_FILENAME = "school.db"


def _is_writable(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".sysgest_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _default_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if _is_writable(exe_dir):
            return exe_dir
        # Installé dans un dossier protégé (ex. Program Files) : données dans le profil.
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(local) / "SYSGEST-SCOL"
    return Path(__file__).resolve().parents[2]


def _resources_dir() -> Path:
    # PyInstaller extrait les ressources embarquées dans sys._MEIPASS.
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if bundle_dir:
        return Path(bundle_dir) / "app" / "resources"
    return Path(__file__).resolve().parents[1] / "resources"


@dataclass(frozen=True)
class Settings:
    base_dir: Path
    db_path: Path
    resources_dir: Path

    @property
    def data_dir(self) -> Path:
        return self.base_dir / "data"

    @property
    def receipts_dir(self) -> Path:
        return self.base_dir / "receipts"

    @property
    def exports_dir(self) -> Path:
        return self.base_dir / "exports"

    @property
    def backups_dir(self) -> Path:
        return self.base_dir / "backups"

    @property
    def logs_dir(self) -> Path:
        return self.base_dir / "logs"

    @property
    def database_url(self) -> URL:
        # URL.create gère correctement les espaces et lettres de lecteur Windows.
        return URL.create("sqlite", database=str(self.db_path))

    def ensure_directories(self) -> None:
        for directory in (
            self.data_dir,
            self.receipts_dir,
            self.exports_dir,
            self.backups_dir,
            self.logs_dir,
            self.db_path.parent,
        ):
            directory.mkdir(parents=True, exist_ok=True)


def load_settings(base_dir: Path | None = None) -> Settings:
    """Construit la configuration (sans cache) à partir de l'environnement."""
    env_home = os.environ.get("SYSGEST_HOME")
    root = Path(base_dir or env_home or _default_base_dir()).resolve()

    env_db = os.environ.get("SYSGEST_DB_PATH")
    db_path = Path(env_db).resolve() if env_db else root / "data" / DB_FILENAME

    return Settings(base_dir=root, db_path=db_path, resources_dir=_resources_dir())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Configuration globale de l'application (calculée une seule fois)."""
    return load_settings()


DEMO_FOLDER = "demo"


def demo_settings() -> Settings:
    """Données de démonstration : dossier racine séparé (demo/data, demo/receipts…).

    Les données fictives ne se mélangent jamais aux données réelles.
    """
    base = Path(os.environ.get("SYSGEST_HOME") or _default_base_dir()).resolve()
    root = base / DEMO_FOLDER
    return Settings(base_dir=root, db_path=root / "data" / DB_FILENAME, resources_dir=_resources_dir())
