"""Constantes métier et techniques de SYSGEST-SCOL.

Toutes les valeurs « codées » (rôles, statuts, modes de paiement par défaut…)
sont centralisées ici afin d'être partagées par les modèles, les services,
l'interface et les tests.
"""

from __future__ import annotations

APP_NAME = "SYSGEST-SCOL"
APP_FULL_NAME = "Système de gestion de la scolarité"
APP_VERSION = "1.3.0"

# ---------------------------------------------------------------------------
# Rôles utilisateurs
# ---------------------------------------------------------------------------
# Les codes stockés en base ne changent jamais (« cashier » reste le code du comptable).
ROLE_ADMIN = "admin"
ROLE_CASHIER = "cashier"
ROLE_DIRECTOR = "director"
ROLE_TEACHER = "teacher"
ROLE_SECRETARY = "secretary"
ROLE_ACCOUNTANT = ROLE_CASHIER

ROLES: tuple[str, ...] = (ROLE_ADMIN, ROLE_CASHIER, ROLE_DIRECTOR, ROLE_TEACHER, ROLE_SECRETARY)

ROLE_LABELS: dict[str, str] = {
    ROLE_ADMIN: "Administrateur",
    ROLE_CASHIER: "Comptable",
    ROLE_DIRECTOR: "Directeur",
    ROLE_TEACHER: "Enseignant",
    ROLE_SECRETARY: "Secrétaire",
}

# ---------------------------------------------------------------------------
# Apparence (préférence enregistrée pour chaque utilisateur)
# ---------------------------------------------------------------------------
THEME_LIGHT = "light"
THEME_DARK = "dark"
THEMES: tuple[str, ...] = (THEME_LIGHT, THEME_DARK)
THEME_LABELS: dict[str, str] = {THEME_LIGHT: "Mode clair", THEME_DARK: "Mode sombre"}

# ---------------------------------------------------------------------------
# Élèves
# ---------------------------------------------------------------------------
GENDER_MALE = "M"
GENDER_FEMALE = "F"
GENDERS: tuple[str, ...] = (GENDER_MALE, GENDER_FEMALE)
GENDER_LABELS: dict[str, str] = {GENDER_MALE: "Masculin", GENDER_FEMALE: "Féminin"}

# Photo d'identité : redimensionnée et stockée en base (JPEG).
PHOTO_EXTENSIONS: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".bmp", ".webp")
PHOTO_MAX_SOURCE_BYTES = 15 * 1024 * 1024
PHOTO_MAX_SIZE = (360, 450)  # largeur × hauteur maximales en pixels

# ---------------------------------------------------------------------------
# Inscriptions
# ---------------------------------------------------------------------------
ENROLLMENT_ACTIVE = "active"
ENROLLMENT_WITHDRAWN = "withdrawn"
ENROLLMENT_TRANSFERRED = "transferred"

ENROLLMENT_STATUSES: tuple[str, ...] = (
    ENROLLMENT_ACTIVE,
    ENROLLMENT_WITHDRAWN,
    ENROLLMENT_TRANSFERRED,
)

ENROLLMENT_STATUS_LABELS: dict[str, str] = {
    ENROLLMENT_ACTIVE: "Inscrit",
    ENROLLMENT_WITHDRAWN: "Abandon",
    ENROLLMENT_TRANSFERRED: "Transféré",
}

# ---------------------------------------------------------------------------
# Statuts de paiement de la scolarité (calculés, jamais stockés)
# ---------------------------------------------------------------------------
PAYMENT_STATUS_UNPAID = "NON PAYÉE"
PAYMENT_STATUS_PARTIAL = "PARTIELLE"
PAYMENT_STATUS_PAID = "PAYÉE"

PAYMENT_STATUSES: tuple[str, ...] = (
    PAYMENT_STATUS_UNPAID,
    PAYMENT_STATUS_PARTIAL,
    PAYMENT_STATUS_PAID,
)

# Modes de paiement créés à l'initialisation (table payment_methods,
# d'autres modes pourront être ajoutés depuis l'application).
DEFAULT_PAYMENT_METHODS: tuple[str, ...] = (
    "Espèces",
    "TMoney",
    "Flooz",
    "Chèque",
    "Virement",
    "Autre",
)

# ---------------------------------------------------------------------------
# Monnaie et reçus
# ---------------------------------------------------------------------------
CURRENCY = "FCFA"
RECEIPT_PREFIX = "REC"
RECEIPT_NUMBER_DIGITS = 6  # REC-2026-000001

# ---------------------------------------------------------------------------
# Compte administrateur initial (le mot de passe doit être changé
# à la première connexion : must_change_password = True)
# ---------------------------------------------------------------------------
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "admin123"
DEFAULT_ADMIN_FULL_NAME = "Administrateur"

# Limite technique de bcrypt : 72 octets.
PASSWORD_MAX_BYTES = 72
MIN_PASSWORD_LENGTH = 8

# Niveaux de l'école primaire. D'autres niveaux (maternelle, 6ème…) restent saisissables librement.
PRIMARY_LEVELS: tuple[str, ...] = ("CP1", "CP2", "CE1", "CE2", "CM1", "CM2")
# Sections proposées quand un niveau compte plusieurs classes (« CP1 A », « CP1 B »).
CLASS_SECTIONS: tuple[str, ...] = ("A", "B", "C", "D")

# Classes créées automatiquement dans une base neuve : une par niveau (nom, niveau).
DEFAULT_CLASSES: tuple[tuple[str, str], ...] = tuple((level, level) for level in PRIMARY_LEVELS)

# Classes et matières que les versions 1.0.x créaient d'office pour un lycée : seules celles-ci
# peuvent être retirées des listes lors du passage au primaire.
LEGACY_DEFAULT_CLASSES: tuple[str, ...] = tuple(
    f"{level} {series}" for level in ("Seconde", "Première", "Terminale") for series in ("A4", "C", "D")
)
LEGACY_SUBJECT_CODES: tuple[str, ...] = ("PC", "SVT", "PHILO", "ALL", "ESP")

# Première année scolaire proposée ; les suivantes sont ajoutées automatiquement.
FIRST_SCHOOL_YEAR = 2025

# Ordre du cursus pour le tri des listes (formes longues et abrégées acceptées).
CLASS_LEVELS: tuple[str, ...] = (
    "Maternelle", "Petite section", "Moyenne section", "Grande section",
    *PRIMARY_LEVELS,
    "6e", "6ème", "5e", "5ème", "4e", "4ème", "3e", "3ème",
    "2nde", "Seconde", "1ère", "Première", "Terminale",
)

# ---------------------------------------------------------------------------
# Enseignants
# ---------------------------------------------------------------------------
TEACHER_MATRICULE_PREFIX = "ENS"

# ---------------------------------------------------------------------------
# Matières, trimestres, notes et bulletins
# ---------------------------------------------------------------------------
# Matières créées dans une base neuve (code, nom), seulement si aucune matière n'existe.
DEFAULT_SUBJECTS: tuple[tuple[str, str], ...] = (
    ("LEC", "Lecture"),
    ("ECR", "Écriture"),
    ("ORTH", "Orthographe et dictée"),
    ("GRAM", "Grammaire et conjugaison"),
    ("EXPR", "Expression écrite"),
    ("MATH", "Mathématiques"),
    ("SCI", "Sciences et éveil"),
    ("HG", "Histoire-Géographie"),
    ("ECM", "Éducation civique et morale"),
    ("DES", "Dessin"),
    ("CHANT", "Chant et récitation"),
    ("EPS", "Éducation physique et sportive"),
)

TERMS_PER_YEAR = 3
TERM_LABEL = "Trimestre {number}"

# Moyennes et bulletins sur 10 ; une évaluation peut garder un autre barème (/20, /40…).
GRADE_MAX_SCORE = 10.0
GRADE_SCALE = f"{GRADE_MAX_SCORE:g}"
EVAL_INTERRO = "interrogation"
EVAL_HOMEWORK = "devoir"
EVAL_EXAM = "composition"
EVALUATION_TYPES: tuple[str, ...] = (EVAL_INTERRO, EVAL_HOMEWORK, EVAL_EXAM)
EVALUATION_TYPE_LABELS: dict[str, str] = {
    EVAL_INTERRO: "Interrogation",
    EVAL_HOMEWORK: "Devoir",
    EVAL_EXAM: "Composition",
}

# Décisions proposées (texte libre accepté) : de fin de trimestre et de fin d'année.
TERM_DECISIONS: tuple[str, ...] = (
    "Félicitations", "Tableau d'honneur", "Encouragements", "Avertissement travail",
    "Avertissement conduite", "Blâme",
)
YEAR_DECISIONS: tuple[str, ...] = ("Admis en classe supérieure", "Redouble", "Exclu")

# ---------------------------------------------------------------------------
# Emploi du temps
# ---------------------------------------------------------------------------
WEEKDAYS: dict[int, str] = {
    1: "Lundi", 2: "Mardi", 3: "Mercredi", 4: "Jeudi", 5: "Vendredi", 6: "Samedi",
}

# ---------------------------------------------------------------------------
# Absences et retards
# ---------------------------------------------------------------------------
ATTENDANCE_ABSENCE = "absence"
ATTENDANCE_LATE = "late"
ATTENDANCE_KINDS: tuple[str, ...] = (ATTENDANCE_ABSENCE, ATTENDANCE_LATE)
ATTENDANCE_KIND_LABELS: dict[str, str] = {ATTENDANCE_ABSENCE: "Absence", ATTENDANCE_LATE: "Retard"}
ATTENDANCE_JUSTIFIED_LABELS: dict[bool, str] = {True: "Justifiée", False: "Non justifiée"}

# ---------------------------------------------------------------------------
# Bibliothèque (statuts calculés, jamais stockés)
# ---------------------------------------------------------------------------
LOAN_DEFAULT_DAYS = 14
LOAN_STATUS_BORROWED = "Emprunté"
LOAN_STATUS_OVERDUE = "En retard"
LOAN_STATUS_RETURNED = "Rendu"
BOOK_STATUS_AVAILABLE = "Disponible"
BOOK_STATUS_UNAVAILABLE = "Indisponible"

# ---------------------------------------------------------------------------
# Matériel scolaire
# ---------------------------------------------------------------------------
EQUIPMENT_NEW = "new"
EQUIPMENT_GOOD = "good"
EQUIPMENT_DAMAGED = "damaged"
EQUIPMENT_OUT_OF_SERVICE = "out_of_service"
EQUIPMENT_CONDITIONS: tuple[str, ...] = (
    EQUIPMENT_NEW, EQUIPMENT_GOOD, EQUIPMENT_DAMAGED, EQUIPMENT_OUT_OF_SERVICE,
)
EQUIPMENT_CONDITION_LABELS: dict[str, str] = {
    EQUIPMENT_NEW: "Neuf",
    EQUIPMENT_GOOD: "Bon état",
    EQUIPMENT_DAMAGED: "Endommagé",
    EQUIPMENT_OUT_OF_SERVICE: "Hors service",
}
MOVEMENT_IN = "in"
MOVEMENT_OUT = "out"
MOVEMENT_TYPES: tuple[str, ...] = (MOVEMENT_IN, MOVEMENT_OUT)
MOVEMENT_TYPE_LABELS: dict[str, str] = {MOVEMENT_IN: "Entrée", MOVEMENT_OUT: "Sortie"}

# ---------------------------------------------------------------------------
# Paramètres de l'établissement (table app_settings)
# ---------------------------------------------------------------------------
SETTING_SCHOOL_NAME = "school_name"
# Noms provisoires (actuel et versions 1.0.x) : l'établissement n'est pas encore renseigné.
SCHOOL_NAME_PLACEHOLDERS: tuple[str, ...] = ("", "NOM DE L'ÉCOLE", "NOM DU LYCÉE")
SETTING_SCHOOL_ADDRESS = "school_address"
SETTING_SCHOOL_PHONE = "school_phone"
SETTING_SCHOOL_EMAIL = "school_email"
SETTING_SCHOOL_LOGO = "school_logo_path"
SETTING_CURRENCY = "currency"
SETTING_RECEIPT_PREFIX = "receipt_prefix"
# Copie du logo dans la base (base64) : il est ainsi inclus dans chaque sauvegarde.
SETTING_SCHOOL_LOGO_DATA = "school_logo_data"
SETTING_LAST_BACKUP_AT = "last_backup_at"
SETTING_LAST_BACKUP_PATH = "last_backup_path"
BACKUP_REMINDER_DAYS = 7

DEFAULT_APP_SETTINGS: dict[str, str] = {
    SETTING_SCHOOL_NAME: "NOM DE L'ÉCOLE",
    SETTING_SCHOOL_ADDRESS: "Adresse de l'établissement",
    SETTING_SCHOOL_PHONE: "",
    SETTING_SCHOOL_EMAIL: "",
    SETTING_SCHOOL_LOGO: "",
    SETTING_CURRENCY: CURRENCY,
    SETTING_RECEIPT_PREFIX: RECEIPT_PREFIX,
}

# ---------------------------------------------------------------------------
# Journal d'audit — actions
# ---------------------------------------------------------------------------
AUDIT_LOGIN = "LOGIN"
AUDIT_LOGIN_FAILED = "LOGIN_FAILED"
AUDIT_LOGOUT = "LOGOUT"
AUDIT_STUDENT_CREATE = "STUDENT_CREATE"
AUDIT_STUDENT_UPDATE = "STUDENT_UPDATE"
AUDIT_STUDENT_DEACTIVATE = "STUDENT_DEACTIVATE"
AUDIT_ENROLLMENT_CREATE = "ENROLLMENT_CREATE"
AUDIT_PAYMENT_CREATE = "PAYMENT_CREATE"
AUDIT_PAYMENT_CANCEL = "PAYMENT_CANCEL"
AUDIT_RECEIPT_CREATE = "RECEIPT_CREATE"
AUDIT_EXPORT = "EXPORT"
AUDIT_IMPORT = "IMPORT"
AUDIT_BACKUP = "BACKUP"
AUDIT_RESTORE = "RESTORE"
AUDIT_USER_CREATE = "USER_CREATE"
AUDIT_USER_UPDATE = "USER_UPDATE"
AUDIT_SYSTEM_INIT = "SYSTEM_INIT"
AUDIT_STUDENT_REACTIVATE = "STUDENT_REACTIVATE"
AUDIT_ENROLLMENT_UPDATE = "ENROLLMENT_UPDATE"
AUDIT_CLASS_CREATE = "CLASS_CREATE"
AUDIT_CLASS_UPDATE = "CLASS_UPDATE"
AUDIT_YEAR_CREATE = "YEAR_CREATE"
AUDIT_YEAR_UPDATE = "YEAR_UPDATE"
AUDIT_YEAR_ACTIVATE = "YEAR_ACTIVATE"
AUDIT_FEE_UPDATE = "FEE_UPDATE"
AUDIT_PASSWORD_CHANGE = "PASSWORD_CHANGE"
AUDIT_PASSWORD_RESET = "PASSWORD_RESET"
AUDIT_SETTINGS_UPDATE = "SETTINGS_UPDATE"
AUDIT_RECEIPT_REGENERATE = "RECEIPT_REGENERATE"
AUDIT_MIGRATION = "MIGRATION"
AUDIT_STUDENT_DELETE = "STUDENT_DELETE"
AUDIT_STUDENT_PHOTO = "STUDENT_PHOTO"
AUDIT_CLASS_DELETE = "CLASS_DELETE"
AUDIT_TEACHER_CREATE = "TEACHER_CREATE"
AUDIT_TEACHER_UPDATE = "TEACHER_UPDATE"
AUDIT_TEACHER_DELETE = "TEACHER_DELETE"
AUDIT_SUBJECT_CREATE = "SUBJECT_CREATE"
AUDIT_SUBJECT_UPDATE = "SUBJECT_UPDATE"
AUDIT_SUBJECT_DELETE = "SUBJECT_DELETE"
AUDIT_ASSIGNMENT_UPDATE = "ASSIGNMENT_UPDATE"
AUDIT_ASSIGNMENT_DELETE = "ASSIGNMENT_DELETE"
AUDIT_GRADE_UPDATE = "GRADE_UPDATE"
AUDIT_GRADE_DELETE = "GRADE_DELETE"
AUDIT_APPRECIATION_UPDATE = "APPRECIATION_UPDATE"
AUDIT_TERM_UPDATE = "TERM_UPDATE"
AUDIT_REPORT_CARD = "REPORT_CARD"
AUDIT_TIMETABLE_UPDATE = "TIMETABLE_UPDATE"
AUDIT_TIMETABLE_DELETE = "TIMETABLE_DELETE"
AUDIT_ATTENDANCE_CREATE = "ATTENDANCE_CREATE"
AUDIT_ATTENDANCE_UPDATE = "ATTENDANCE_UPDATE"
AUDIT_ATTENDANCE_DELETE = "ATTENDANCE_DELETE"
AUDIT_BOOK_UPDATE = "BOOK_UPDATE"
AUDIT_BOOK_DELETE = "BOOK_DELETE"
AUDIT_LOAN_CREATE = "LOAN_CREATE"
AUDIT_LOAN_RETURN = "LOAN_RETURN"
AUDIT_EQUIPMENT_UPDATE = "EQUIPMENT_UPDATE"
AUDIT_EQUIPMENT_DELETE = "EQUIPMENT_DELETE"
AUDIT_EQUIPMENT_MOVEMENT = "EQUIPMENT_MOVEMENT"

AUDIT_ACTION_LABELS: dict[str, str] = {
    AUDIT_LOGIN: "Connexion",
    AUDIT_LOGIN_FAILED: "Échec de connexion",
    AUDIT_LOGOUT: "Déconnexion",
    AUDIT_STUDENT_CREATE: "Ajout élève",
    AUDIT_STUDENT_UPDATE: "Modification élève",
    AUDIT_STUDENT_DEACTIVATE: "Désactivation élève",
    AUDIT_STUDENT_REACTIVATE: "Réactivation élève",
    AUDIT_ENROLLMENT_CREATE: "Inscription",
    AUDIT_ENROLLMENT_UPDATE: "Modification inscription",
    AUDIT_PAYMENT_CREATE: "Paiement",
    AUDIT_PAYMENT_CANCEL: "Annulation paiement",
    AUDIT_RECEIPT_CREATE: "Création reçu",
    AUDIT_RECEIPT_REGENERATE: "Régénération reçu",
    AUDIT_EXPORT: "Export",
    AUDIT_IMPORT: "Import",
    AUDIT_BACKUP: "Sauvegarde",
    AUDIT_RESTORE: "Restauration",
    AUDIT_USER_CREATE: "Création utilisateur",
    AUDIT_USER_UPDATE: "Modification utilisateur",
    AUDIT_PASSWORD_CHANGE: "Changement mot de passe",
    AUDIT_PASSWORD_RESET: "Réinitialisation mot de passe",
    AUDIT_CLASS_CREATE: "Création classe",
    AUDIT_CLASS_UPDATE: "Modification classe",
    AUDIT_YEAR_CREATE: "Création année scolaire",
    AUDIT_YEAR_UPDATE: "Modification année scolaire",
    AUDIT_YEAR_ACTIVATE: "Activation année scolaire",
    AUDIT_FEE_UPDATE: "Frais de scolarité",
    AUDIT_SETTINGS_UPDATE: "Paramètres",
    AUDIT_SYSTEM_INIT: "Initialisation",
    AUDIT_MIGRATION: "Mise à jour de la base",
    AUDIT_STUDENT_DELETE: "Suppression élève",
    AUDIT_STUDENT_PHOTO: "Photo élève",
    AUDIT_CLASS_DELETE: "Suppression classe",
    AUDIT_TEACHER_CREATE: "Ajout enseignant",
    AUDIT_TEACHER_UPDATE: "Modification enseignant",
    AUDIT_TEACHER_DELETE: "Suppression enseignant",
    AUDIT_SUBJECT_CREATE: "Ajout matière",
    AUDIT_SUBJECT_UPDATE: "Modification matière",
    AUDIT_SUBJECT_DELETE: "Suppression matière",
    AUDIT_ASSIGNMENT_UPDATE: "Attribution de cours",
    AUDIT_ASSIGNMENT_DELETE: "Retrait d'attribution",
    AUDIT_GRADE_UPDATE: "Saisie / modification de notes",
    AUDIT_GRADE_DELETE: "Suppression de notes",
    AUDIT_APPRECIATION_UPDATE: "Appréciation",
    AUDIT_TERM_UPDATE: "Trimestre",
    AUDIT_REPORT_CARD: "Bulletin",
    AUDIT_TIMETABLE_UPDATE: "Emploi du temps",
    AUDIT_TIMETABLE_DELETE: "Suppression créneau",
    AUDIT_ATTENDANCE_CREATE: "Absence / retard",
    AUDIT_ATTENDANCE_UPDATE: "Modification absence / retard",
    AUDIT_ATTENDANCE_DELETE: "Suppression absence / retard",
    AUDIT_BOOK_UPDATE: "Livre",
    AUDIT_BOOK_DELETE: "Suppression livre",
    AUDIT_LOAN_CREATE: "Emprunt",
    AUDIT_LOAN_RETURN: "Retour de livre",
    AUDIT_EQUIPMENT_UPDATE: "Matériel",
    AUDIT_EQUIPMENT_DELETE: "Suppression matériel",
    AUDIT_EQUIPMENT_MOVEMENT: "Mouvement de matériel",
}

# ---------------------------------------------------------------------------
# Formats d'affichage
# ---------------------------------------------------------------------------
DATE_FORMAT = "%d/%m/%Y"
DATETIME_FORMAT = "%d/%m/%Y %H:%M"
