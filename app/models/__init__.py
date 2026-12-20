"""Modèles ORM. L'import de ce paquet enregistre toutes les tables dans Base.metadata."""

from app.models.app_setting import AppSetting
from app.models.attendance import Attendance
from app.models.audit_log import AuditLog
from app.models.base import Base
from app.models.class_model import SchoolClass
from app.models.enrollment import Enrollment
from app.models.equipment import EquipmentCategory, EquipmentMovement, SchoolEquipment
from app.models.grade import Grade, ReportCard, SubjectAppreciation
from app.models.library import LibraryBook, LibraryCategory, LibraryLoan
from app.models.payment import Payment
from app.models.payment_method import PaymentMethod
from app.models.receipt import Receipt, ReceiptSequence
from app.models.school_year import SchoolYear
from app.models.student import Student
from app.models.subject import ClassSubject, Subject
from app.models.teacher import Teacher, teacher_subjects
from app.models.term import Term
from app.models.timetable import TimetableSlot
from app.models.tuition_fee import TuitionFee
from app.models.user import User

__all__ = [
    "AppSetting",
    "Attendance",
    "AuditLog",
    "Base",
    "ClassSubject",
    "Enrollment",
    "EquipmentCategory",
    "EquipmentMovement",
    "Grade",
    "LibraryBook",
    "LibraryCategory",
    "LibraryLoan",
    "Payment",
    "PaymentMethod",
    "Receipt",
    "ReceiptSequence",
    "ReportCard",
    "SchoolClass",
    "SchoolEquipment",
    "SchoolYear",
    "Student",
    "Subject",
    "SubjectAppreciation",
    "Teacher",
    "Term",
    "TimetableSlot",
    "TuitionFee",
    "User",
    "teacher_subjects",
]
