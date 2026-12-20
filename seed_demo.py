"""Crée une base de DÉMONSTRATION réaliste, séparée des données réelles.

Utilisation :
    python seed_demo.py            # crée demo/ si elle n'existe pas
    python seed_demo.py --reset    # supprime et recrée demo/
    python -m app.main --demo      # lance l'application sur ces données

Comptes créés : admin / admin123, caisse / caisse123, directeur / directeur123.
"""

from __future__ import annotations

import argparse
import random
import shutil
import sys
from datetime import date, timedelta
from io import BytesIO

from PIL import Image, ImageDraw

from app.config.constants import ROLE_CASHIER, ROLE_DIRECTOR
from app.config.settings import demo_settings
from app.database.database import Database
from app.database.init_db import initialize_database
from app.models import User
from app.services.container import build_services
from app.services.payment_service import PaymentInput
from app.services.permissions import CurrentUser
from app.services.student_service import StudentData
from app.services.teacher_service import TeacherData
from app.utils.logger import setup_logging
from app.utils.security import hash_password

LAST_NAMES = ["AGBEKO", "AMEGAN", "KOFFI", "MENSAH", "AKAKPO", "DOSSOU", "KPODAR", "LAWSON", "ADJOVI",
              "SOSSOU", "TOGBE", "AHADJI", "GBEDEMAH", "KLUTSE", "ATTIOGBE", "DJOSSOU", "EKUE", "FOLLY",
              "HOUNKPATI", "NOUWAVI", "ABALO", "BATAKA", "KODJO", "SEGBEFIA", "AMOUZOU"]
BOY_NAMES = ["Kossi", "Komlan", "Yao", "Kofi", "Edem", "Elom", "Sena", "Mawuli", "Yawo", "Kodjo",
             "Selom", "Delali", "Jean", "Marc", "Paul"]
GIRL_NAMES = ["Akouvi", "Ama", "Afi", "Abla", "Adjoa", "Enyonam", "Esi", "Dzifa", "Mawuena", "Sika",
              "Yayra", "Delphine", "Grâce", "Esther", "Marie"]
QUARTIERS = ["Bè", "Tokoin", "Adidogomé", "Agoè", "Nyékonakpoè", "Hédzranawoé", "Kégué", "Baguida"]
# Frais annuels par niveau (les classes et les années sont créées par l'initialisation de la base).
FEES = {"CP1": 60_000, "CP2": 60_000, "CE1": 65_000, "CE2": 65_000, "CM1": 70_000, "CM2": 80_000}
METHODS = ["Espèces", "Espèces", "Espèces", "TMoney", "Flooz", "Chèque", "Virement"]


def signature_png(rng: random.Random) -> bytes:
    """Signature manuscrite factice (courbe aléatoire) pour illustrer les reçus."""
    image = Image.new("RGBA", (600, 200), (255, 255, 255, 0))
    draw = ImageDraw.Draw(image)
    x, y = 40, 120
    points = [(x, y)]
    for _ in range(14):
        x += rng.randint(20, 45)
        y = max(40, min(170, y + rng.randint(-45, 45)))
        points.append((x, y))
    draw.line(points, fill=(11, 31, 77, 255), width=5, joint="curve")
    draw.line([(60, 160), (x - 20, 150)], fill=(11, 31, 77, 255), width=3)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def phone(rng: random.Random) -> str:
    return rng.choice(["90", "91", "92", "93", "70", "79", "98", "99"]) + "".join(str(rng.randint(0, 9)) for _ in range(6))


def main() -> int:
    parser = argparse.ArgumentParser(description="Crée la base de démonstration SYSGEST-SCOL.")
    parser.add_argument("--reset", action="store_true", help="supprime la démonstration existante")
    args = parser.parse_args()

    settings = demo_settings()
    if settings.base_dir.exists():
        if not args.reset:
            print(f"La démonstration existe déjà : {settings.base_dir}\nUtilisez --reset pour la recréer.")
            return 1
        shutil.rmtree(settings.base_dir)
    settings.ensure_directories()
    setup_logging(settings.logs_dir)

    rng = random.Random(2026)
    database = Database(settings.database_url)
    initialize_database(database)
    services = build_services(database, settings)

    with database.session_scope() as session:
        admin_user = session.query(User).filter_by(username="admin").one()
        admin_user.must_change_password = False
    admin = services.auth.authenticate("admin", "admin123")
    services.app_settings.update_school_info(
        admin, "École Primaire de Démonstration", "BP 1234, Lomé — Togo", "+228 22 00 00 00", "contact@ecole-demo.tg"
    )
    for username, name, role, password in (("caisse", "Afi AMEGAN", ROLE_CASHIER, "caisse123"),
                                           ("directeur", "Komlan MENSAH", ROLE_DIRECTOR, "directeur123")):
        services.users.create_user(admin, username, name, role, password)
    with database.session_scope() as session:
        for user in session.query(User).all():
            user.must_change_password = False
        cashier_row = session.query(User).filter_by(username="caisse").one()
        cashier = CurrentUser(cashier_row.id, cashier_row.username, cashier_row.full_name, cashier_row.role)

    today = date.today()
    current = services.school.get_active_year()
    start = current.start_date.year
    previous = next(y for y in services.school.list_years() if y.start_date.year == start - 1)
    by_level = {}
    classes = []
    for klass in services.school.list_classes():  # CP1 à CM2
        fee = FEES[klass.level]
        services.tuition.set_fee(admin, klass.id, current.id, fee, "Scolarité annuelle")
        services.tuition.set_fee(admin, klass.id, previous.id, fee - 5_000, "Scolarité annuelle")
        classes.append((klass, fee))
        by_level[klass.level] = (klass, fee)
        # Un seul enseignant par classe : il a toutes les matières.
        teacher = services.teachers.create(admin, TeacherData(
            services.teachers.suggest_matricule(), rng.choice(LAST_NAMES), rng.choice(BOY_NAMES + GIRL_NAMES),
            phone=phone(rng)))
        services.school.move_teacher(admin, teacher.id, None, klass.id)
        services.subjects.assign_all_subjects(admin, current.id, klass.id)
    levels = list(FEES)
    years_count = len(services.school.list_years())

    payments = 0
    for index in range(48):
        girl = rng.random() < 0.5
        last = rng.choice(LAST_NAMES)
        first = rng.choice(GIRL_NAMES if girl else BOY_NAMES)
        level_index = index % len(classes)
        klass, fee = classes[level_index]
        level_rank = levels.index(klass.level)
        birth_year = start - 6 - level_rank
        student = services.students.create_student(admin, StudentData(
            matricule=f"ELV-{start}-{index + 1:04d}",
            last_name=last, first_name=first, gender="F" if girl else "M",
            birth_date=date(birth_year, rng.randint(1, 12), rng.randint(1, 28)),
            birth_place="Lomé", phone=None,
            address=f"{rng.choice(QUARTIERS)}, Lomé",
            guardian_name=f"{rng.choice(['M.', 'Mme'])} {last} {rng.choice(BOY_NAMES + GIRL_NAMES)}",
            guardian_phone=phone(rng),
        ))
        guardian = services.students.get_student(student.id)

        # Historique : l'année précédente dans la classe inférieure, entièrement payée.
        if level_rank > 0 and rng.random() < 0.6:
            prev_class, prev_fee = by_level[levels[level_rank - 1]]
            old = services.enrollments.enroll(admin, student.id, prev_class.id, previous.id, date(start - 1, 9, 5))
            services.payments.record_payment(cashier, PaymentInput(
                old.id, prev_fee - 5_000, "Espèces", guardian.guardian_name, guardian.guardian_phone,
                date(start - 1, 10, rng.randint(1, 28)), None, signature_png(rng), signature_png(rng)))
            payments += 1

        enrollment = services.enrollments.enroll(admin, student.id, klass.id, current.id, date(start, 9, 2))
        roll = rng.random()
        if roll < 0.25:
            continue  # NON PAYÉE
        installments = [fee] if roll > 0.7 else [rng.choice([15_000, 20_000, 25_000, 40_000])]
        if roll > 0.7 and rng.random() < 0.5:
            first_part = fee // 2
            installments = [first_part, fee - first_part]
        for amount in installments:
            method = rng.choice(METHODS)
            services.payments.record_payment(cashier, PaymentInput(
                enrollment.id, amount, method, guardian.guardian_name, guardian.guardian_phone,
                today - timedelta(days=rng.randint(0, 45)),
                f"TX{rng.randint(100000, 999999)}" if method in ("TMoney", "Flooz", "Virement") else None,
                signature_png(rng), signature_png(rng)))
            payments += 1

    # Une composition sur 10 par matière au premier trimestre.
    term = services.grades.list_terms(current.id)[0]
    for klass, _fee in classes:
        for assignment in services.subjects.list_assignments(current.id, klass.id):
            lines = services.grades.grade_sheet(assignment.id, term.id)
            services.grades.save_evaluation(admin, assignment.id, term.id, "composition", "Composition n° 1",
                                            term.start_date, 10,
                                            {line.enrollment_id: rng.randint(6, 20) / 2 for line in lines})

    # Un paiement annulé, pour illustrer la traçabilité.
    last_payment = services.payments.list_payments(year_id=current.id, limit=1)[0]
    services.payments.cancel_payment(admin, last_payment.id, "Erreur de saisie du montant (démonstration)")
    services.backups.create_backup(admin)
    database.dispose()

    print("Base de démonstration créée :", settings.db_path)
    print(f"  48 élèves, {len(classes)} classes, {years_count} années scolaires, {payments} paiements (1 annulé)")
    print("  Comptes : admin / admin123 · caisse / caisse123 · directeur / directeur123")
    print("Lancer : python -m app.main --demo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
