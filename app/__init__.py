"""SYSGEST-SCOL — Système de gestion de la scolarité d'un lycée."""

import sys

__version__ = "0.1.0"

if sys.platform == "win32":
    # Python 3.12 interroge WMI dans platform.machine()/uname() (appelé par SQLAlchemy à
    # l'import). Sur certains postes, WMI met plusieurs minutes à répondre et bloque le
    # démarrage. Sans WMI, Python utilise la variable PROCESSOR_ARCHITECTURE : même résultat.
    import platform

    def _wmi_unavailable(*_args, **_kwargs):
        raise OSError("Requête WMI désactivée par SYSGEST-SCOL")

    if hasattr(platform, "_wmi_query"):
        platform._wmi_query = _wmi_unavailable
