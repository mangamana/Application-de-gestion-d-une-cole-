"""Thème visuel de l'application : palettes claire et sombre, feuille de style Qt.

Les couleurs sont des « jetons » (``theme.SURFACE``, ``theme.TEXT``…) qu'il faut
toujours lire au moment de construire un widget, jamais copier dans une constante
de module : ``apply(mode)`` les remplace lors d'un changement de thème.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from app.config.constants import THEME_DARK, THEME_LIGHT, THEMES

_ICONS = Path(__file__).resolve().parents[1] / "resources" / "icons"


@dataclass(frozen=True)
class Palette:
    PRIMARY: str            # fond appuyé de la marque (survol du bouton principal)
    PRIMARY_LIGHT: str      # bouton principal, focus, accent des graphiques
    ACCENT_TEXT: str        # titres et textes aux couleurs de la marque
    ON_PRIMARY: str         # texte sur fond coloré
    SIDEBAR_BG: str
    SIDEBAR_TEXT: str
    SIDEBAR_HOVER: str
    SIDEBAR_ACTIVE: str
    SIDEBAR_MUTED: str
    BACKGROUND: str
    SURFACE: str
    SURFACE_ALT: str        # en-têtes de tableau, lignes alternées
    HOVER: str
    BORDER: str
    INPUT_BORDER: str
    GRID: str
    TEXT: str
    TEXT_MUTED: str
    DISABLED_BG: str
    DISABLED_TEXT: str
    SELECTION: str
    SELECTION_STRONG: str
    SUCCESS: str            # textes et indicateurs
    SUCCESS_BUTTON: str
    SUCCESS_BUTTON_HOVER: str
    WARNING: str
    DANGER: str
    DANGER_BUTTON: str
    DANGER_BUTTON_HOVER: str
    DANGER_BG: str
    INFO: str
    INFO_BG: str
    INFO_BORDER: str
    WARN_BG: str
    WARN_BORDER: str
    WARN_TEXT: str
    ARROW_ICON: str
    ARROW_UP_ICON: str


LIGHT = Palette(
    PRIMARY="#1E3A8A", PRIMARY_LIGHT="#2563EB", ACCENT_TEXT="#1E3A8A", ON_PRIMARY="#FFFFFF",
    SIDEBAR_BG="#0F172A", SIDEBAR_TEXT="#CBD5E1", SIDEBAR_HOVER="#1E293B", SIDEBAR_ACTIVE="#1D4ED8",
    SIDEBAR_MUTED="#64748B",
    BACKGROUND="#F1F5F9", SURFACE="#FFFFFF", SURFACE_ALT="#F8FAFC", HOVER="#F1F5F9",
    BORDER="#E2E8F0", INPUT_BORDER="#CBD5E1", GRID="#EEF2F7",
    TEXT="#0F172A", TEXT_MUTED="#64748B", DISABLED_BG="#94A3B8", DISABLED_TEXT="#94A3B8",
    SELECTION="#DBEAFE", SELECTION_STRONG="#BFDBFE",
    SUCCESS="#16A34A", SUCCESS_BUTTON="#16A34A", SUCCESS_BUTTON_HOVER="#15803D",
    WARNING="#D97706",
    DANGER="#DC2626", DANGER_BUTTON="#DC2626", DANGER_BUTTON_HOVER="#B91C1C", DANGER_BG="#FEF2F2",
    INFO="#0891B2", INFO_BG="#EFF6FF", INFO_BORDER="#BFDBFE",
    WARN_BG="#FFFBEB", WARN_BORDER="#FCD34D", WARN_TEXT="#92400E",
    ARROW_ICON="chevron-down.svg",
    ARROW_UP_ICON="chevron-up.svg",
)

DARK = Palette(
    PRIMARY="#1D4ED8", PRIMARY_LIGHT="#3B82F6", ACCENT_TEXT="#93C5FD", ON_PRIMARY="#FFFFFF",
    SIDEBAR_BG="#020617", SIDEBAR_TEXT="#CBD5E1", SIDEBAR_HOVER="#1E293B", SIDEBAR_ACTIVE="#1D4ED8",
    SIDEBAR_MUTED="#64748B",
    BACKGROUND="#0B1220", SURFACE="#111827", SURFACE_ALT="#172033", HOVER="#1F2937",
    BORDER="#263244", INPUT_BORDER="#334155", GRID="#1F2A3A",
    TEXT="#E5E7EB", TEXT_MUTED="#94A3B8", DISABLED_BG="#475569", DISABLED_TEXT="#64748B",
    SELECTION="#1E3A8A", SELECTION_STRONG="#1E40AF",
    SUCCESS="#4ADE80", SUCCESS_BUTTON="#15803D", SUCCESS_BUTTON_HOVER="#166534",
    WARNING="#FBBF24",
    DANGER="#F87171", DANGER_BUTTON="#DC2626", DANGER_BUTTON_HOVER="#B91C1C", DANGER_BG="#3B1515",
    INFO="#22D3EE", INFO_BG="#172554", INFO_BORDER="#1E40AF",
    WARN_BG="#3A2A0A", WARN_BORDER="#92400E", WARN_TEXT="#FCD34D",
    ARROW_ICON="chevron-down-light.svg",
    ARROW_UP_ICON="chevron-up-light.svg",
)

PALETTES: dict[str, Palette] = {THEME_LIGHT: LIGHT, THEME_DARK: DARK}

_TEMPLATE = """
QWidget {{
    font-family: "Segoe UI", "Arial";
    font-size: 10pt;
    color: {TEXT};
}}
QMainWindow, #ContentArea {{
    background-color: {BACKGROUND};
}}
QScrollArea {{
    background: transparent;
}}
QToolTip {{
    background-color: {SURFACE};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 4px;
}}

/* ----- Barre latérale ----- */
#Sidebar {{
    background-color: {SIDEBAR_BG};
}}
#SidebarTitle {{
    color: #FFFFFF;
    font-size: 16pt;
    font-weight: 700;
    padding: 18px 16px 2px 16px;
}}
#SidebarSubtitle {{
    color: {SIDEBAR_TEXT};
    font-size: 8.5pt;
    padding: 0 16px 16px 16px;
}}
#SidebarButton {{
    background: transparent;
    color: {SIDEBAR_TEXT};
    border: none;
    border-radius: 6px;
    text-align: left;
    padding: 9px 14px;
    margin: 1px 10px;
}}
#SidebarButton:hover {{
    background-color: {SIDEBAR_HOVER};
    color: #FFFFFF;
}}
#SidebarButton:checked {{
    background-color: {SIDEBAR_ACTIVE};
    color: #FFFFFF;
    font-weight: 600;
}}
#SidebarNav, #SidebarScroll, #SidebarScroll > QWidget > QWidget {{
    background-color: {SIDEBAR_BG};
}}
#SidebarSection {{
    color: {SIDEBAR_MUTED};
    font-size: 7.5pt;
    font-weight: 700;
    padding: 12px 22px 3px 22px;
}}
#SidebarFooter {{
    color: {SIDEBAR_MUTED};
    font-size: 8pt;
    padding: 12px 16px;
}}

/* ----- En-tête de page ----- */
#PageTitle {{
    font-size: 18pt;
    font-weight: 700;
    color: {TEXT};
}}
#PageSubtitle {{
    color: {TEXT_MUTED};
}}

/* ----- Cartes ----- */
#Card, #StatCard {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
#StatCardTitle {{
    color: {TEXT_MUTED};
    font-size: 9pt;
    font-weight: 600;
}}
#StatCardValue {{
    font-size: 20pt;
    font-weight: 700;
}}
#CardTitle {{
    font-size: 11pt;
    font-weight: 700;
}}
#MutedLabel {{
    color: {TEXT_MUTED};
}}
#ImageFrame {{
    border: 1px dashed {INPUT_BORDER};
    border-radius: 8px;
    background: {SURFACE_ALT};
}}

/* ----- Boutons ----- */
QPushButton#PrimaryButton {{
    background-color: {PRIMARY_LIGHT};
    color: {ON_PRIMARY};
    border: none;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 600;
}}
QPushButton#PrimaryButton:hover {{
    background-color: {PRIMARY};
}}
QPushButton#PrimaryButton:disabled {{
    background-color: {DISABLED_BG};
}}

QStatusBar {{
    background-color: {SURFACE};
    border-top: 1px solid {BORDER};
    color: {TEXT_MUTED};
}}

QDialog, QMessageBox {{
    background-color: {BACKGROUND};
}}
QMenu {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
}}
QMenu::item:selected {{
    background-color: {SELECTION};
}}

/* ----- Champs de saisie ----- */
QLineEdit, QComboBox, QDateEdit, QTimeEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
    background-color: {SURFACE};
    border: 1px solid {INPUT_BORDER};
    border-radius: 6px;
    padding: 5px 8px;
    min-height: 22px;
    selection-background-color: {SELECTION_STRONG};
    selection-color: {TEXT};
}}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QTimeEdit:focus, QSpinBox:focus,
QDoubleSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border: 1px solid {PRIMARY_LIGHT};
}}
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled, QTimeEdit:disabled {{
    background-color: {SURFACE_ALT};
    color: {TEXT_MUTED};
}}
QSpinBox, QDoubleSpinBox, QTimeEdit {{
    padding-right: 24px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button, QTimeEdit::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 22px;
    border: none;
    border-left: 1px solid {BORDER};
}}
QSpinBox::down-button, QDoubleSpinBox::down-button, QTimeEdit::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 22px;
    border: none;
    border-left: 1px solid {BORDER};
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QTimeEdit::up-arrow {{
    image: url("{ARROW_UP}");
    width: 11px;
    height: 11px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QTimeEdit::down-arrow {{
    image: url("{ARROW}");
    width: 11px;
    height: 11px;
}}
QLineEdit[invalid="true"] {{
    border: 1px solid {DANGER};
    background-color: {DANGER_BG};
}}
QComboBox::drop-down, QDateEdit::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    border: none;
    border-left: 1px solid {BORDER};
    width: 28px;
}}
QComboBox::down-arrow, QDateEdit::down-arrow {{
    image: url("{ARROW}");
    width: 14px;
    height: 14px;
}}
QComboBox::down-arrow:on {{
    top: 1px;
}}
QComboBox QAbstractItemView {{
    background: {SURFACE};
    color: {TEXT};
    selection-background-color: {SELECTION};
    selection-color: {TEXT};
}}

QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {DISABLED_BG};
    border-radius: 4px;
    background-color: {SURFACE};
}}
QRadioButton::indicator {{
    border-radius: 8px;
}}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background-color: {PRIMARY_LIGHT};
    border: 1px solid {PRIMARY_LIGHT};
}}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border: 1px solid {PRIMARY_LIGHT};
}}

/* ----- Tableaux ----- */
QTableView, QListView, QTreeView {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 8px;
    gridline-color: {GRID};
    alternate-background-color: {SURFACE_ALT};
    selection-background-color: {SELECTION};
    selection-color: {TEXT};
}}
QHeaderView::section {{
    background-color: {SURFACE_ALT};
    color: {TEXT_MUTED};
    font-weight: 600;
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 7px 6px;
}}
QTableCornerButton::section {{
    background-color: {SURFACE_ALT};
    border: none;
}}

/* ----- Boutons génériques ----- */
QPushButton {{
    background-color: {SURFACE};
    border: 1px solid {INPUT_BORDER};
    border-radius: 6px;
    padding: 7px 14px;
}}
QPushButton:hover {{
    background-color: {HOVER};
}}
QPushButton:disabled {{
    color: {DISABLED_TEXT};
    background-color: {SURFACE_ALT};
}}
QPushButton#DangerButton {{
    background-color: {DANGER_BUTTON};
    color: {ON_PRIMARY};
    border: none;
    font-weight: 600;
}}
QPushButton#DangerButton:hover {{
    background-color: {DANGER_BUTTON_HOVER};
}}
QPushButton#SuccessButton {{
    background-color: {SUCCESS_BUTTON};
    color: {ON_PRIMARY};
    border: none;
    font-weight: 600;
    padding: 10px 20px;
}}
QPushButton#SuccessButton:hover {{
    background-color: {SUCCESS_BUTTON_HOVER};
}}
QPushButton#SuccessButton:disabled, QPushButton#DangerButton:disabled {{
    background-color: {DISABLED_BG};
}}
QPushButton#TopBarButton {{
    border: none;
    background: transparent;
    color: {TEXT_MUTED};
    padding: 6px 10px;
}}
QPushButton#TopBarButton:hover {{
    background-color: {HOVER};
    color: {TEXT};
}}

/* ----- Onglets et groupes ----- */
QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 8px;
    background: {SURFACE};
    top: -1px;
}}
QTabBar::tab {{
    background: transparent;
    border: none;
    padding: 9px 16px;
    color: {TEXT_MUTED};
}}
QTabBar::tab:selected {{
    color: {ACCENT_TEXT};
    border-bottom: 2px solid {PRIMARY_LIGHT};
    font-weight: 600;
}}
QTabBar::tab:hover {{
    color: {TEXT};
}}
QGroupBox {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 8px;
    margin-top: 16px;
    padding: 14px 12px 12px 12px;
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 4px;
    color: {ACCENT_TEXT};
}}
QGroupBox QLabel {{
    font-weight: normal;
}}

/* ----- Barres de défilement ----- */
QScrollBar:vertical {{
    background: transparent;
    width: 12px;
    margin: 0;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 12px;
    margin: 0;
}}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background: {INPUT_BORDER};
    border-radius: 5px;
    min-height: 24px;
    min-width: 24px;
    margin: 2px;
}}
QScrollBar::handle:hover {{
    background: {DISABLED_BG};
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0;
    height: 0;
}}
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
}}

/* ----- Barre supérieure ----- */
#TopBar {{
    background-color: {SURFACE};
    border-bottom: 1px solid {BORDER};
}}
#TopBarUser {{
    font-weight: 600;
}}
#YearBadge {{
    background-color: {INFO_BG};
    color: {ACCENT_TEXT};
    border: 1px solid {INFO_BORDER};
    border-radius: 10px;
    padding: 3px 10px;
    font-weight: 600;
}}
#DemoBadge {{
    background-color: {WARN_BG};
    color: {WARN_TEXT};
    border: 1px solid {WARN_BORDER};
    border-radius: 10px;
    padding: 3px 10px;
    font-weight: 700;
}}

/* ----- Bandeaux ----- */
#InfoBanner {{
    background-color: {INFO_BG};
    border: 1px solid {INFO_BORDER};
    border-radius: 8px;
    padding: 10px 12px;
    color: {ACCENT_TEXT};
}}
#WarningBanner {{
    background-color: {WARN_BG};
    border: 1px solid {WARN_BORDER};
    border-radius: 8px;
    padding: 10px 12px;
    color: {WARN_TEXT};
}}
#ErrorLabel {{
    color: {DANGER};
    font-weight: 600;
}}
#BalanceValue {{
    font-size: 15pt;
    font-weight: 700;
}}
#SectionTitle {{
    font-size: 11pt;
    font-weight: 700;
    color: {ACCENT_TEXT};
}}

/* ----- Connexion ----- */
#LoginBackground {{
    background-color: {SIDEBAR_BG};
}}
#LoginCard {{
    background-color: {SURFACE};
    border-radius: 14px;
}}
#LoginTitle {{
    font-size: 22pt;
    font-weight: 800;
    color: {ACCENT_TEXT};
}}
QPushButton#LoginButton {{
    background-color: {PRIMARY_LIGHT};
    color: {ON_PRIMARY};
    border: none;
    border-radius: 8px;
    padding: 11px;
    font-size: 11pt;
    font-weight: 700;
}}
QPushButton#LoginButton:hover {{
    background-color: {PRIMARY};
}}
"""


def build_stylesheet(palette: Palette) -> str:
    values = asdict(palette)
    values["ARROW"] = (_ICONS / palette.ARROW_ICON).as_posix()
    values["ARROW_UP"] = (_ICONS / palette.ARROW_UP_ICON).as_posix()
    return _TEMPLATE.format(**values)


# ---------------------------------------------------------------------------- état courant
MODE: str = THEME_LIGHT
STYLESHEET: str = ""

# Jetons exposés comme attributs du module (remplacés par apply()).
PRIMARY = PRIMARY_LIGHT = ACCENT_TEXT = ON_PRIMARY = ""
SIDEBAR_BG = SIDEBAR_TEXT = SIDEBAR_HOVER = SIDEBAR_ACTIVE = SIDEBAR_MUTED = ""
BACKGROUND = SURFACE = SURFACE_ALT = HOVER = BORDER = INPUT_BORDER = GRID = ""
TEXT = TEXT_MUTED = DISABLED_BG = DISABLED_TEXT = SELECTION = SELECTION_STRONG = ""
SUCCESS = SUCCESS_BUTTON = SUCCESS_BUTTON_HOVER = WARNING = ""
DANGER = DANGER_BUTTON = DANGER_BUTTON_HOVER = DANGER_BG = ""
INFO = INFO_BG = INFO_BORDER = WARN_BG = WARN_BORDER = WARN_TEXT = ARROW_ICON = ARROW_UP_ICON = ""


def apply(mode: str) -> None:
    """Active une palette : met à jour les jetons et la feuille de style.

    N'affecte que les widgets créés ensuite (voir ``apply_to_application``).
    """
    global MODE, STYLESHEET
    if mode not in THEMES:
        mode = THEME_LIGHT
    palette = PALETTES[mode]
    globals().update(asdict(palette))
    MODE = mode
    STYLESHEET = build_stylesheet(palette)


def is_dark() -> bool:
    return MODE == THEME_DARK


def apply_to_application(app, mode: str) -> None:
    """Palette Qt (boîtes de dialogue système, calendriers…) et feuille de style."""
    from PySide6.QtGui import QColor, QPalette

    apply(mode)
    pal = QPalette()
    roles = QPalette.ColorRole
    for role, color in (
        (roles.Window, BACKGROUND), (roles.WindowText, TEXT), (roles.Base, SURFACE),
        (roles.AlternateBase, SURFACE_ALT), (roles.Text, TEXT), (roles.Button, SURFACE),
        (roles.ButtonText, TEXT), (roles.ToolTipBase, SURFACE), (roles.ToolTipText, TEXT),
        (roles.Highlight, SELECTION_STRONG), (roles.HighlightedText, TEXT),
        (roles.PlaceholderText, TEXT_MUTED), (roles.Link, PRIMARY_LIGHT), (roles.BrightText, ON_PRIMARY),
    ):
        pal.setColor(role, QColor(color))
    for role in (roles.Text, roles.WindowText, roles.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(DISABLED_TEXT))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET)
    from app.widgets.icons import clear_cache

    clear_cache()


apply(THEME_LIGHT)
