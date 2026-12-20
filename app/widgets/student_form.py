"""Formulaire d'ajout / modification d'un élève (photo, doublons, inscription optionnelle)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from app.exceptions import PossibleDuplicateError
from app.services.container import Services
from app.services.permissions import PERM_ENROLLMENTS_EDIT, CurrentUser
from app.services.student_service import StudentData, prepare_photo
from app.views.ui_helpers import (
    combo_value,
    confirm,
    date_edit,
    fill_class_combo,
    from_qdate,
    make_button,
    muted,
    select_combo_value,
    to_qdate,
    ui_guard,
)
from app.widgets.icons import icon

PHOTO_SIZE = (120, 150)
_UNCHANGED = object()


def photo_pixmap(photo: bytes | None, width: int, height: int) -> QPixmap | None:
    """Vignette d'une photo stockée (None si absente ou illisible)."""
    if not photo:
        return None
    pixmap = QPixmap()
    if not pixmap.loadFromData(photo):
        return None
    return pixmap.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)


class PhotoBox(QLabel):
    """Cadre photo d'identité (affiche « Aucune photo » si vide)."""

    def __init__(self, width: int = PHOTO_SIZE[0], height: int = PHOTO_SIZE[1],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = (width, height)
        self.setObjectName("ImageFrame")
        self.setFixedSize(width, height)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_photo(None)

    def set_photo(self, photo: bytes | None) -> None:
        pixmap = photo_pixmap(photo, self._size[0] - 6, self._size[1] - 6)
        if pixmap is None:
            self.clear()
            self.setText("Aucune\nphoto")
        else:
            self.setPixmap(pixmap)


class StudentFormDialog(QDialog):
    def __init__(self, services: Services, user: CurrentUser, student_id: int | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._user = user
        self._student_id = student_id
        self.saved_student_id: int | None = None
        self.setWindowTitle("Modifier l'élève" if student_id else "Nouvel élève")
        self.setMinimumWidth(560)

        self.matricule = QLineEdit()
        self.matricule.setMaxLength(30)
        generate = make_button("Générer", icon_name="refresh", slot=self._generate_matricule,
                               tooltip="Propose le prochain matricule libre.")
        matricule_row = QHBoxLayout()
        matricule_row.addWidget(self.matricule, 1)
        matricule_row.addWidget(generate)

        self.last_name = QLineEdit()
        self.first_name = QLineEdit()
        self.gender = QComboBox()
        self.gender.addItem("— Non renseigné —", None)
        self.gender.addItem("Masculin", "M")
        self.gender.addItem("Féminin", "F")
        self.birth_date = date_edit(optional=True, max_today=True)
        self.birth_place = QLineEdit()
        self.phone = QLineEdit()
        self.phone.setPlaceholderText("ex. 90 00 00 00")
        self.address = QLineEdit()
        self.guardian_name = QLineEdit()
        self.guardian_phone = QLineEdit()
        self.guardian_phone.setPlaceholderText("ex. 91 00 00 00")
        self.guardian_address = QLineEdit()

        # Photo : appliquée après l'enregistrement de l'élève (_UNCHANGED = ne rien modifier).
        self._photo: bytes | None = None
        self._photo_change: object = _UNCHANGED
        self.photo_box = PhotoBox()
        photo_column = QVBoxLayout()
        photo_column.addWidget(self.photo_box)
        photo_column.addWidget(make_button("Choisir…", icon_name="upload", slot=self.choose_photo))
        self.remove_photo_button = make_button("Retirer", icon_name="cancel", slot=self.remove_photo)
        photo_column.addWidget(self.remove_photo_button)
        photo_column.addStretch(1)

        identity = QGroupBox("Identité")
        form = QFormLayout()
        form.addRow("Matricule * :", matricule_row)
        form.addRow("Nom * :", self.last_name)
        form.addRow("Prénom(s) * :", self.first_name)
        form.addRow("Sexe :", self.gender)
        form.addRow("Date de naissance :", self.birth_date)
        form.addRow("Lieu de naissance :", self.birth_place)
        identity_row = QHBoxLayout()
        identity_row.addLayout(form, 1)
        identity_row.addSpacing(10)
        identity_row.addLayout(photo_column)
        identity.setLayout(identity_row)

        contact = QGroupBox("Coordonnées de l'élève")
        form2 = QFormLayout(contact)
        form2.addRow("Téléphone :", self.phone)
        form2.addRow("Adresse :", self.address)

        guardian = QGroupBox("Parent / Tuteur")
        form_guardian = QFormLayout(guardian)
        form_guardian.addRow("Nom :", self.guardian_name)
        form_guardian.addRow("Téléphone :", self.guardian_phone)
        form_guardian.addRow("Adresse :", self.guardian_address)

        layout = QVBoxLayout(self)
        layout.addWidget(identity)
        layout.addWidget(contact)
        layout.addWidget(guardian)

        self.class_combo: QComboBox | None = None
        self._active_year = services.school.get_active_year()
        if student_id is None and self._active_year and user.can(PERM_ENROLLMENTS_EDIT):
            enroll = QGroupBox(f"Inscription pour l'année {self._active_year.label} (facultatif)")
            form3 = QFormLayout(enroll)
            self.class_combo = QComboBox()
            fill_class_combo(self.class_combo, services.school.list_classes(include_inactive=False),
                             all_label="— Ne pas inscrire maintenant —")
            form3.addRow("Classe :", self.class_combo)
            layout.addWidget(enroll)

        layout.addWidget(muted("* champs obligatoires"))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
        buttons.button(QDialogButtonBox.StandardButton.Save).setIcon(icon("check"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if student_id:
            self._load(student_id)
        else:
            self._generate_matricule()
        self.remove_photo_button.setEnabled(self._photo is not None)

    def _generate_matricule(self) -> None:
        year = self._active_year.start_date.year if getattr(self, "_active_year", None) else date.today().year
        self.matricule.setText(self._services.students.suggest_matricule(year))

    def _load(self, student_id: int) -> None:
        s = self._services.students.get_student(student_id)
        self.matricule.setText(s.matricule)
        self.last_name.setText(s.last_name)
        self.first_name.setText(s.first_name)
        select_combo_value(self.gender, s.gender)
        if s.birth_date:
            self.birth_date.setDate(to_qdate(s.birth_date))
        self.birth_place.setText(s.birth_place or "")
        self.phone.setText(s.phone or "")
        self.address.setText(s.address or "")
        self.guardian_name.setText(s.guardian_name or "")
        self.guardian_phone.setText(s.guardian_phone or "")
        self.guardian_address.setText(s.guardian_address or "")
        self._photo = self._services.students.get_photo(student_id)
        self.photo_box.set_photo(self._photo)

    # ------------------------------------------------------------ photo
    def choose_photo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choisir la photo de l'élève", str(Path.home() / "Pictures"),
                                              "Images (*.jpg *.jpeg *.png *.bmp *.webp)")
        if not path:
            return
        with ui_guard(self, "la lecture de la photo") as guard:
            photo = prepare_photo(Path(path))
        if guard.ok:
            self._set_photo(photo)

    def remove_photo(self) -> None:
        self._set_photo(None)

    def _set_photo(self, photo: bytes | None) -> None:
        self._photo = photo
        self._photo_change = photo
        self.photo_box.set_photo(photo)
        self.remove_photo_button.setEnabled(photo is not None)

    def data(self) -> StudentData:
        return StudentData(
            matricule=self.matricule.text(),
            last_name=self.last_name.text(),
            first_name=self.first_name.text(),
            gender=combo_value(self.gender),
            birth_date=from_qdate(self.birth_date.date()),
            birth_place=self.birth_place.text(),
            phone=self.phone.text(),
            address=self.address.text(),
            guardian_name=self.guardian_name.text(),
            guardian_phone=self.guardian_phone.text(),
            guardian_address=self.guardian_address.text(),
        )

    def _store(self, allow_duplicate: bool):
        students = self._services.students
        if self._student_id:
            return students.update_student(self._user, self._student_id, self.data(), allow_duplicate)
        return students.create_student(self._user, self.data(), allow_duplicate)

    def save(self) -> None:
        with ui_guard(self, "l'enregistrement de l'élève") as guard:
            try:
                student = self._store(allow_duplicate=False)
            except PossibleDuplicateError as exc:
                if not confirm(self, "Doublon probable", f"{exc}\n\nEnregistrer quand même ?", danger=True):
                    return
                student = self._store(allow_duplicate=True)
            self.saved_student_id = student.id
        if not guard.ok:
            return
        if self._photo_change is not _UNCHANGED:
            with ui_guard(self, "l'enregistrement de la photo") as photo_guard:
                self._services.students.set_photo(self._user, student.id, self._photo_change)
            if photo_guard.ok:
                self._photo_change = _UNCHANGED
            else:
                self._student_id = student.id  # élève enregistré ; seule la photo a échoué
                return
        class_id = combo_value(self.class_combo) if self.class_combo is not None else None
        if class_id and self._active_year:
            with ui_guard(self, "l'inscription") as enroll_guard:
                self._services.enrollments.enroll(self._user, student.id, class_id, self._active_year.id)
            if not enroll_guard.ok:
                # L'élève est créé ; seule l'inscription a échoué (message déjà affiché).
                self._student_id = student.id
        self.accept()
