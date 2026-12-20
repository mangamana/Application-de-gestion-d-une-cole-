CREATE TABLE app_settings (
	"key" VARCHAR(100) NOT NULL, 
	value TEXT, 
	CONSTRAINT pk_app_settings PRIMARY KEY ("key")
);

CREATE TABLE classes (
	id INTEGER NOT NULL, 
	name VARCHAR(50) NOT NULL, 
	level VARCHAR(30) NOT NULL, 
	series VARCHAR(20), 
	capacity INTEGER, 
	is_active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_classes PRIMARY KEY (id), 
	CONSTRAINT ck_classes_capacity_positive CHECK (capacity IS NULL OR capacity > 0), 
	CONSTRAINT uq_classes_name UNIQUE (name)
);

CREATE TABLE payment_methods (
	id INTEGER NOT NULL, 
	name VARCHAR(50) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	CONSTRAINT pk_payment_methods PRIMARY KEY (id), 
	CONSTRAINT uq_payment_methods_name UNIQUE (name)
);

CREATE TABLE receipt_sequences (
	year INTEGER NOT NULL, 
	last_number INTEGER NOT NULL, 
	CONSTRAINT pk_receipt_sequences PRIMARY KEY (year), 
	CONSTRAINT ck_receipt_sequences_last_number_positive CHECK (last_number >= 0)
);

CREATE TABLE school_years (
	id INTEGER NOT NULL, 
	label VARCHAR(20) NOT NULL, 
	start_date DATE NOT NULL, 
	end_date DATE NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_school_years PRIMARY KEY (id), 
	CONSTRAINT ck_school_years_dates_order CHECK (end_date > start_date), 
	CONSTRAINT uq_school_years_label UNIQUE (label)
);

CREATE TABLE students (
	id INTEGER NOT NULL, 
	matricule VARCHAR(30) NOT NULL, 
	first_name VARCHAR(100) NOT NULL, 
	last_name VARCHAR(100) NOT NULL, 
	gender VARCHAR(1), 
	birth_date DATE, 
	birth_place VARCHAR(100), 
	phone VARCHAR(30), 
	address VARCHAR(255), 
	guardian_name VARCHAR(150), 
	guardian_phone VARCHAR(30), 
	is_active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_students PRIMARY KEY (id), 
	CONSTRAINT ck_students_gender_valid CHECK (gender IS NULL OR gender IN ('M', 'F')), 
	CONSTRAINT ck_students_matricule_not_empty CHECK (length(trim(matricule)) > 0), 
	CONSTRAINT uq_students_matricule UNIQUE (matricule)
);

CREATE TABLE users (
	id INTEGER NOT NULL, 
	username VARCHAR(50) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	full_name VARCHAR(150) NOT NULL, 
	role VARCHAR(20) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	must_change_password BOOLEAN NOT NULL, 
	last_login_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_users PRIMARY KEY (id), 
	CONSTRAINT ck_users_role_valid CHECK (role IN ('admin', 'cashier', 'director')), 
	CONSTRAINT uq_users_username UNIQUE (username)
);

CREATE TABLE audit_logs (
	id INTEGER NOT NULL, 
	user_id INTEGER, 
	username VARCHAR(50), 
	action VARCHAR(50) NOT NULL, 
	entity_type VARCHAR(50), 
	entity_id INTEGER, 
	description TEXT, 
	created_at DATETIME NOT NULL, 
	CONSTRAINT pk_audit_logs PRIMARY KEY (id), 
	CONSTRAINT fk_audit_logs_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE enrollments (
	id INTEGER NOT NULL, 
	student_id INTEGER NOT NULL, 
	class_id INTEGER NOT NULL, 
	school_year_id INTEGER NOT NULL, 
	enrollment_date DATE NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_enrollments PRIMARY KEY (id), 
	CONSTRAINT uq_enrollments_student_year UNIQUE (student_id, school_year_id), 
	CONSTRAINT ck_enrollments_status_valid CHECK (status IN ('active', 'withdrawn', 'transferred')), 
	CONSTRAINT fk_enrollments_student_id_students FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE RESTRICT, 
	CONSTRAINT fk_enrollments_class_id_classes FOREIGN KEY(class_id) REFERENCES classes (id) ON DELETE RESTRICT, 
	CONSTRAINT fk_enrollments_school_year_id_school_years FOREIGN KEY(school_year_id) REFERENCES school_years (id) ON DELETE RESTRICT
);

CREATE TABLE tuition_fees (
	id INTEGER NOT NULL, 
	class_id INTEGER NOT NULL, 
	school_year_id INTEGER NOT NULL, 
	amount INTEGER NOT NULL, 
	description VARCHAR(255), 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_tuition_fees PRIMARY KEY (id), 
	CONSTRAINT uq_tuition_fees_class_year UNIQUE (class_id, school_year_id), 
	CONSTRAINT ck_tuition_fees_amount_positive CHECK (amount > 0), 
	CONSTRAINT fk_tuition_fees_class_id_classes FOREIGN KEY(class_id) REFERENCES classes (id) ON DELETE RESTRICT, 
	CONSTRAINT fk_tuition_fees_school_year_id_school_years FOREIGN KEY(school_year_id) REFERENCES school_years (id) ON DELETE RESTRICT
);

CREATE TABLE payments (
	id INTEGER NOT NULL, 
	enrollment_id INTEGER NOT NULL, 
	amount INTEGER NOT NULL, 
	payment_method VARCHAR(50) NOT NULL, 
	payer_name VARCHAR(150) NOT NULL, 
	payer_phone VARCHAR(30), 
	payment_date DATE NOT NULL, 
	reference VARCHAR(100), 
	recorded_by INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	is_cancelled BOOLEAN NOT NULL, 
	cancelled_at DATETIME, 
	cancelled_by INTEGER, 
	cancel_reason TEXT, 
	CONSTRAINT pk_payments PRIMARY KEY (id), 
	CONSTRAINT ck_payments_amount_positive CHECK (amount > 0), 
	CONSTRAINT ck_payments_payer_name_not_empty CHECK (length(trim(payer_name)) > 0), 
	CONSTRAINT ck_payments_cancel_requires_reason CHECK (is_cancelled = 0 OR (cancel_reason IS NOT NULL AND length(trim(cancel_reason)) > 0 AND cancelled_at IS NOT NULL)), 
	CONSTRAINT fk_payments_enrollment_id_enrollments FOREIGN KEY(enrollment_id) REFERENCES enrollments (id) ON DELETE RESTRICT, 
	CONSTRAINT fk_payments_recorded_by_users FOREIGN KEY(recorded_by) REFERENCES users (id) ON DELETE RESTRICT, 
	CONSTRAINT fk_payments_cancelled_by_users FOREIGN KEY(cancelled_by) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE TABLE receipts (
	id INTEGER NOT NULL, 
	payment_id INTEGER NOT NULL, 
	receipt_number VARCHAR(30) NOT NULL, 
	pdf_path VARCHAR(500), 
	payer_signature BLOB, 
	agent_signature BLOB, 
	issued_at DATETIME NOT NULL, 
	issued_by INTEGER NOT NULL, 
	CONSTRAINT pk_receipts PRIMARY KEY (id), 
	CONSTRAINT uq_receipts_payment_id UNIQUE (payment_id), 
	CONSTRAINT fk_receipts_payment_id_payments FOREIGN KEY(payment_id) REFERENCES payments (id) ON DELETE RESTRICT, 
	CONSTRAINT uq_receipts_receipt_number UNIQUE (receipt_number), 
	CONSTRAINT fk_receipts_issued_by_users FOREIGN KEY(issued_by) REFERENCES users (id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX uq_school_years_single_active ON school_years (is_active) WHERE is_active = 1;

CREATE INDEX ix_students_names ON students (last_name, first_name);

CREATE INDEX ix_audit_logs_action ON audit_logs (action);

CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at);

CREATE INDEX ix_audit_logs_user_id ON audit_logs (user_id);

CREATE INDEX ix_enrollments_class_id ON enrollments (class_id);

CREATE INDEX ix_enrollments_student_id ON enrollments (student_id);

CREATE INDEX ix_enrollments_school_year_id ON enrollments (school_year_id);

CREATE INDEX ix_tuition_fees_class_id ON tuition_fees (class_id);

CREATE INDEX ix_tuition_fees_school_year_id ON tuition_fees (school_year_id);

CREATE INDEX ix_payments_payment_date ON payments (payment_date);

CREATE INDEX ix_payments_enrollment_id ON payments (enrollment_id);
