"""Assemblage de tous les services (un seul point de construction)."""

from __future__ import annotations

from dataclasses import dataclass

from app.config.settings import Settings
from app.database.database import Database
from app.services.attendance_service import AttendanceService
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.backup_service import BackupService
from app.services.enrollment_service import EnrollmentService
from app.services.equipment_service import EquipmentService
from app.services.grade_service import GradeService
from app.services.export_service import ExportService
from app.services.import_service import ImportService
from app.services.library_service import LibraryService
from app.services.payment_service import PaymentService
from app.services.receipt_service import ReceiptService
from app.services.report_card_service import ReportCardService
from app.services.report_service import ReportService
from app.services.school_service import SchoolService
from app.services.search_service import SearchService
from app.services.setup_service import SetupService
from app.services.settings_service import SettingsService
from app.services.student_service import StudentService
from app.services.student_sheet_service import StudentSheetService
from app.services.subject_service import SubjectService
from app.services.teacher_service import TeacherService
from app.services.timetable_service import TimetableService
from app.services.tuition_service import TuitionService
from app.services.user_service import UserService


@dataclass
class Services:
    database: Database
    settings: Settings
    audit: AuditService
    auth: AuthService
    users: UserService
    school: SchoolService
    tuition: TuitionService
    students: StudentService
    student_sheets: StudentSheetService
    teachers: TeacherService
    subjects: SubjectService
    grades: GradeService
    report_cards: ReportCardService
    timetable: TimetableService
    attendance: AttendanceService
    library: LibraryService
    equipment: EquipmentService
    search: SearchService
    setup: SetupService
    enrollments: EnrollmentService
    app_settings: SettingsService
    receipts: ReceiptService
    payments: PaymentService
    reports: ReportService
    imports: ImportService
    exports: ExportService
    backups: BackupService


def build_services(database: Database, settings: Settings) -> Services:
    app_settings = SettingsService(database, settings)
    school = SchoolService(database)
    receipts = ReceiptService(database, settings, app_settings)
    payments = PaymentService(database, receipts)
    reports = ReportService(database, payments)
    students = StudentService(database)
    enrollments = EnrollmentService(database)
    grades = GradeService(database)
    backups = BackupService(database, settings)
    return Services(
        database=database,
        settings=settings,
        audit=AuditService(database),
        auth=AuthService(database),
        users=UserService(database),
        school=school,
        tuition=TuitionService(database),
        students=students,
        student_sheets=StudentSheetService(database, settings, app_settings, students, enrollments, payments),
        enrollments=enrollments,
        teachers=TeacherService(database),
        subjects=SubjectService(database),
        grades=grades,
        report_cards=ReportCardService(database, settings, app_settings, grades),
        timetable=TimetableService(database),
        attendance=AttendanceService(database),
        library=LibraryService(database),
        equipment=EquipmentService(database),
        search=SearchService(database, students, payments),
        setup=SetupService(database, backups),
        app_settings=app_settings,
        receipts=receipts,
        payments=payments,
        reports=reports,
        imports=ImportService(database),
        exports=ExportService(database, settings, school, payments, reports, app_settings),
        backups=backups,
    )
