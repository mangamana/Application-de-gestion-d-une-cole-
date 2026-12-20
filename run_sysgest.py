"""Lanceur utilisé par PyInstaller (équivalent à ``python -m app.main``)."""

import sys

from app.main import main

if __name__ == "__main__":
    sys.exit(main())
