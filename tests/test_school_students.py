"""Classes, années scolaires, frais, élèves et inscriptions."""

from __future__ import annotations

from datetime import date

import pytest

from app.config.constants import ENROLLMENT_WITHDRAWN
from app.exceptions import BusinessRuleError, PermissionDeniedError, ValidationError
from app.services.student_service import StudentData


def _student(services, admin, matricule="ELV-100", last="Kodjo", first="Awa", **extra):
    return services.students.create_student(
        admin, StudentData(matricule=matricule, last_name=last, first_name=first, **extra)
    )


# ----------------------------------------------------------------- années scolaires
def test_single_active_year(services, admin, setup):
    new = services.school.create_year(admin, "2027-2028", date(2027, 9, 1), date(2028, 7, 31))
    assert not new.is_active
    services.school.set_active_year(admin, new.id)
    assert services.school.get_active_year().label == "2027-2028"
    assert sum(y.is_active for y in services.school.list_years()) == 1


@pytest.mark.parametrize("label", ["2026", "2026-2028", "abcd-efgh"])
def test_invalid_year_label(services, admin, label):
    with pytest.raises(ValidationError):
        services.school.create_year(admin, label, date(2026, 9, 1), date(2027, 7, 1))


def test_year_dates_order(services, admin):
    with pytest.raises(ValidationError, match="postérieure"):
        services.school.create_year(admin, "2026-2027", date(2027, 9, 1), date(2026, 9, 1))


# ----------------------------------------------------------------- classes et frais
def test_classes_sorted_by_level(services, admin, setup):
    services.school.create_class(admin, "6e A", "6e")
    services.school.create_class(admin, "Terminale D", "Terminale", series="D")
    assert [c.name for c in services.school.list_classes()] == ["6e A", "4e A", "3e A", "Terminale D"]


def test_duplicate_class_name_case_insensitive(services, admin, setup):
    with pytest.raises(ValidationError, match="existe déjà"):
        services.school.create_class(admin, "4E a", "4e")


def test_fee_upsert_and_copy(services, admin, setup):
    services.tuition.set_fee(admin, setup["c4"].id, setup["year"].id, "160 000")
    assert services.tuition.get_fee(setup["c4"].id, setup["year"].id) == 160_000
    next_year = services.school.create_year(admin, "2027-2028", date(2027, 9, 1), date(2028, 7, 31))
    assert services.tuition.copy_fees(admin, setup["year"].id, next_year.id) == 2
    assert services.tuition.copy_fees(admin, setup["year"].id, next_year.id) == 0
    fees = {f.class_name: f.amount for f in services.tuition.list_fees(next_year.id)}
    assert fees == {"4e A": 160_000, "3e A": 175_000}


def test_fee_must_be_positive(services, admin, setup):
    with pytest.raises(ValidationError):
        services.tuition.set_fee(admin, setup["c4"].id, setup["year"].id, 0)


# ----------------------------------------------------------------- élèves
def test_create_student(services, admin):
    s = _student(services, admin, matricule="elv-100", gender="Féminin", birth_date="14/05/2012",
                 phone="90 12 34 56", guardian_phone="+228 91 00 00 00")
    assert s.matricule == "ELV-100"
    assert s.gender == "F"
    assert s.birth_date == date(2012, 5, 14)
    assert s.phone == "90123456"
    assert s.guardian_phone == "+22891000000"


def test_duplicate_matricule(services, admin):
    _student(services, admin)
    with pytest.raises(ValidationError, match="déjà utilisé"):
        _student(services, admin, matricule="elv-100", last="Autre")


@pytest.mark.parametrize(
    "field,value",
    [("matricule", ""), ("last_name", "  "), ("first_name", None)],
)
def test_required_fields(services, admin, field, value):
    data = {"matricule": "M1", "last_name": "A", "first_name": "B", field: value}
    with pytest.raises(ValidationError, match="obligatoire"):
        services.students.create_student(admin, StudentData(**data))


@pytest.mark.parametrize(
    "extra",
    [{"phone": "12"}, {"birth_date": "31/02/2012"}, {"gender": "X"}, {"birth_date": "01/01/2099"}],
)
def test_invalid_student_values(services, admin, extra):
    with pytest.raises(ValidationError):
        _student(services, admin, **extra)


def test_update_student(services, admin):
    s = _student(services, admin)
    updated = services.students.update_student(
        admin, s.id, StudentData(matricule="ELV-100", last_name="Kodjo", first_name="Awa Marie",
                                 guardian_name="Mme Kodjo")
    )
    assert updated.first_name == "Awa Marie"
    assert services.students.get_student(s.id).guardian_name == "Mme Kodjo"


def test_update_cannot_steal_matricule(services, admin):
    _student(services, admin)
    other = _student(services, admin, matricule="ELV-200", last="Amah")
    with pytest.raises(ValidationError):
        services.students.update_student(
            admin, other.id, StudentData(matricule="ELV-100", last_name="Amah", first_name="K")
        )


def test_search_by_name_matricule_phone_guardian(services, admin, setup):
    a = _student(services, admin, phone="90112233", guardian_name="Koffi Mensah")
    b = _student(services, admin, matricule="ELV-200", last="Amah", first="Kossi", guardian_phone="99887766")
    services.enrollments.enroll(admin, a.id, setup["c4"].id, setup["year"].id)

    def ids(query, **kw):
        return {r.id for r in services.students.search(query, **kw)}

    assert ids("kodjo") == {a.id}
    assert ids("KOSSI") == {b.id}
    assert ids("elv-2") == {b.id}
    assert ids("90112233") == {a.id}
    assert ids("99 88 77") == {b.id}
    assert ids("mensah") == {a.id}
    assert ids("") == {a.id, b.id}
    assert ids("", class_id=setup["c4"].id) == {a.id}
    assert ids("", year_id=setup["year"].id, enrolled_only=True) == {a.id}
    row = services.students.search("kodjo")[0]
    assert row.class_name == "4e A"


def test_search_escapes_wildcards(services, admin):
    _student(services, admin)
    assert services.students.search("%") == []


def test_deactivate_student(services, admin, cashier_user):
    s = _student(services, admin)
    with pytest.raises(PermissionDeniedError):
        services.students.set_active(cashier_user, s.id, False)
    services.students.set_active(admin, s.id, False)
    assert services.students.search("kodjo") == []
    assert len(services.students.search("kodjo", include_inactive=True)) == 1


def test_suggest_matricule(services, admin):
    assert services.students.suggest_matricule(2026) == "ELV-2026-0001"
    _student(services, admin, matricule="ELV-2026-0007")
    assert services.students.suggest_matricule(2026) == "ELV-2026-0008"


# ----------------------------------------------------------------- inscriptions
def test_enrollment_over_years_keeps_single_student(services, admin, enrolled):
    next_year = services.school.create_year(admin, "2027-2028", date(2027, 9, 1), date(2028, 7, 31))
    services.enrollments.enroll(admin, enrolled["student"].id, enrolled["c3"].id, next_year.id)
    history = services.enrollments.list_for_student(enrolled["student"].id)
    assert [(e.year_label, e.class_name) for e in history] == [("2027-2028", "3e A"), ("2026-2027", "4e A")]
    assert services.students.count_students() == 1


def test_double_enrollment_same_year(services, admin, enrolled):
    with pytest.raises(BusinessRuleError, match="déjà inscrit"):
        services.enrollments.enroll(admin, enrolled["student"].id, enrolled["c3"].id, enrolled["year"].id)


def test_class_capacity(services, admin, setup):
    small = services.school.create_class(admin, "6e A", "6e", capacity=1)
    s1 = _student(services, admin, matricule="A1")
    s2 = _student(services, admin, matricule="A2", first="Ama")  # autre élève (pas un doublon)
    services.enrollments.enroll(admin, s1.id, small.id, setup["year"].id)
    with pytest.raises(BusinessRuleError, match="complète"):
        services.enrollments.enroll(admin, s2.id, small.id, setup["year"].id)


def test_inactive_student_cannot_be_enrolled(services, admin, setup):
    s = _student(services, admin)
    services.students.set_active(admin, s.id, False)
    with pytest.raises(BusinessRuleError, match="désactivé"):
        services.enrollments.enroll(admin, s.id, setup["c4"].id, setup["year"].id)


def test_change_class_updates_due_amount(services, admin, enrolled):
    eid = enrolled["enrollment"].id
    assert services.enrollments.balance(eid).due == 150_000
    services.enrollments.update_enrollment(admin, eid, enrolled["c3"].id, "active")
    assert services.enrollments.balance(eid).due == 175_000
    services.enrollments.update_enrollment(admin, eid, enrolled["c3"].id, ENROLLMENT_WITHDRAWN)
    assert services.enrollments.get(eid).status_label == "Abandon"


# ----------------------------------------------------------------- frais en lot
def test_set_fees_in_bulk(services, admin, setup):
    year_id = setup["year"].id
    c2 = services.school.create_class(admin, "Seconde A4", "Seconde", "A4")
    changed = services.tuition.set_fees(admin, year_id, {
        setup["c4"].id: "160 000",   # modifié (était 150 000)
        setup["c3"].id: 175_000,     # inchangé
        c2.id: "180000",             # nouveau
    })
    assert changed == 2
    fees = {f.class_name: (f.amount, f.series) for f in services.tuition.list_fees(year_id)}
    assert fees["4e A"][0] == 160_000 and fees["3e A"][0] == 175_000
    assert fees["Seconde A4"] == (180_000, "A4")
    # Valeur vide : montant conservé.
    assert services.tuition.set_fees(admin, year_id, {c2.id: ""}) == 0
    assert services.tuition.get_fee(c2.id, year_id) == 180_000


def test_set_fees_validates_everything_before_saving(services, admin, setup):
    from app.exceptions import PermissionDeniedError

    year_id = setup["year"].id
    with pytest.raises(ValidationError, match="3e A"):
        services.tuition.set_fees(admin, year_id, {setup["c4"].id: 200_000, setup["c3"].id: "abc"})
    assert services.tuition.get_fee(setup["c4"].id, year_id) == 150_000  # rien n'a été enregistré
    with pytest.raises(ValidationError):
        services.tuition.set_fees(admin, year_id, {setup["c4"].id: 0})
    cashier = services.users.create_user(admin, "caisse2", "Caisse", "cashier", "motdepasse1")
    from app.services.permissions import CurrentUser
    with pytest.raises(PermissionDeniedError):
        services.tuition.set_fees(CurrentUser(cashier.id, "caisse2", "Caisse", "cashier"), year_id,
                                  {setup["c4"].id: 1000})
