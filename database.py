"""
SQLite database schema and operations
"""

import sqlite3
import os
from util import get_current_timestamp
import config


def get_db_path():
    """Get database file path"""
    db_path = getattr(config, 'DATABASE_PATH', 'lead_intake.db')
    return db_path


def init_database():
    """Initialize SQLite database with schema"""
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Create Parents table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS parents (
            parent_id TEXT PRIMARY KEY,
            primary_phone_e164 TEXT,
            primary_email TEXT,
            first_name TEXT,
            last_name TEXT,
            preferred_channel TEXT,
            language TEXT,
            postal_code TEXT,
            status TEXT DEFAULT 'new',
            created_at TEXT,
            updated_at TEXT,
            error TEXT
        )
    ''')
    
    # Create index for deduplication
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_parents_phone ON parents(primary_phone_e164)
    ''')
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_parents_email ON parents(primary_email)
    ''')
    
    # Create Teachers table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS teachers (
            teacher_id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            email TEXT,
            phone TEXT,
            notes TEXT,
            created_at TEXT,
            updated_at TEXT
        )
    ''')
    
    # Create index for teachers
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_teachers_name ON teachers(name)
    ''')
    
    # Create Students table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS students (
            student_id TEXT PRIMARY KEY,
            parent_id TEXT,
            first_name TEXT,
            last_name TEXT,
            age_text TEXT,
            age_years REAL,
            program_interest TEXT,
            pipeline_stage_rollup TEXT,
            active_services TEXT,
            inactive_services TEXT,
            class_day TEXT,
            class_time TEXT,
            teacher_id TEXT,
            added_date TEXT,
            created_at TEXT,
            updated_at TEXT,
            FOREIGN KEY (parent_id) REFERENCES parents(parent_id),
            FOREIGN KEY (teacher_id) REFERENCES teachers(teacher_id)
        )
    ''')
    
    # Add added_date column if it doesn't exist (for existing databases)
    try:
        cursor.execute('ALTER TABLE students ADD COLUMN added_date TEXT')
    except sqlite3.OperationalError:
        pass  # Column already exists
    
    # Create index for deduplication
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_students_parent_name ON students(parent_id, first_name, last_name)
    ''')
    
    # Create Subscriptions table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS subscriptions (
            subscription_id TEXT PRIMARY KEY,
            student_id TEXT,
            subscription_key TEXT UNIQUE,
            service_code TEXT,
            instrument TEXT,
            duration_min INTEGER,
            is_trial INTEGER DEFAULT 0,
            pipeline_stage TEXT,
            class_day TEXT,
            class_time TEXT,
            source_form_name TEXT,
            source_submission_date TEXT,
            source_intake_id TEXT,
            notes TEXT,
            created_at TEXT,
            updated_at TEXT,
            FOREIGN KEY (student_id) REFERENCES students(student_id)
        )
    ''')
    
    # Add class_day and class_time columns if they don't exist (for existing databases)
    try:
        cursor.execute('ALTER TABLE subscriptions ADD COLUMN class_day TEXT')
    except sqlite3.OperationalError:
        pass  # Column already exists
    try:
        cursor.execute('ALTER TABLE subscriptions ADD COLUMN class_time TEXT')
    except sqlite3.OperationalError:
        pass  # Column already exists
    
    # Create indexes
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_subscriptions_key ON subscriptions(subscription_key)
    ''')
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_subscriptions_student_intake ON subscriptions(student_id, source_intake_id)
    ''')
    
    # Create RawIntake tracking table (to track processed rows)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS raw_intake_processed (
            row_index INTEGER,
            intake_id TEXT,
            processing_status TEXT,
            processed_at TEXT,
            processing_error TEXT,
            PRIMARY KEY (row_index, intake_id)
        )
    ''')
    
    # Create Attendance table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS attendance (
            attendance_id TEXT PRIMARY KEY,
            student_id TEXT,
            student_name_original TEXT,
            class_date TEXT NOT NULL,
            class_time TEXT,
            class_name TEXT,
            teacher_id TEXT,
            attended INTEGER DEFAULT 0,
            attendance_status TEXT DEFAULT 'TBD',
            skipped_reason TEXT,
            gave_24h_notice INTEGER DEFAULT 0,
            credit INTEGER DEFAULT 0,
            pay_teacher INTEGER DEFAULT 0,
            day_of_student TEXT,
            week TEXT,
            notes TEXT,
            created_at TEXT,
            updated_at TEXT,
            FOREIGN KEY (student_id) REFERENCES students(student_id),
            FOREIGN KEY (teacher_id) REFERENCES teachers(teacher_id)
        )
    ''')
    
    # Add attendance_status column if it doesn't exist (for existing databases)
    try:
        cursor.execute('ALTER TABLE attendance ADD COLUMN attendance_status TEXT DEFAULT "TBD"')
        # Migrate existing data: attended=1 -> 'yes', attended=0 -> 'no'
        cursor.execute('UPDATE attendance SET attendance_status = CASE WHEN attended = 1 THEN "yes" ELSE "no" END WHERE attendance_status IS NULL')
    except sqlite3.OperationalError:
        pass  # Column already exists
    
    # Add student_name_original column if it doesn't exist (for existing databases)
    try:
        cursor.execute('ALTER TABLE attendance ADD COLUMN student_name_original TEXT')
    except sqlite3.OperationalError:
        pass  # Column already exists
    
    # Create indexes for attendance
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_attendance_student_date ON attendance(student_id, class_date)
    ''')
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_attendance_date ON attendance(class_date)
    ''')
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_attendance_teacher ON attendance(teacher_id)
    ''')
    
    # Create Schedule Templates table (for recurring schedules)
    # Note: Templates are created per subscription (service), not per student
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS schedule_templates (
            template_id TEXT PRIMARY KEY,
            student_id TEXT,
            subscription_id TEXT,
            class_day TEXT NOT NULL,
            class_time TEXT NOT NULL,
            class_name TEXT,
            teacher_id TEXT,
            duration_min INTEGER DEFAULT 60,
            is_active INTEGER DEFAULT 1,
            start_date TEXT,
            end_date TEXT,
            notes TEXT,
            created_at TEXT,
            updated_at TEXT,
            FOREIGN KEY (student_id) REFERENCES students(student_id),
            FOREIGN KEY (subscription_id) REFERENCES subscriptions(subscription_id),
            FOREIGN KEY (teacher_id) REFERENCES teachers(teacher_id)
        )
    ''')
    
    # Add subscription_id column if it doesn't exist (for existing databases)
    try:
        cursor.execute('ALTER TABLE schedule_templates ADD COLUMN subscription_id TEXT')
    except sqlite3.OperationalError:
        pass  # Column already exists
    
    # Create Days Off table (holidays, closures)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS days_off (
            day_off_id TEXT PRIMARY KEY,
            date TEXT NOT NULL UNIQUE,
            reason TEXT,
            is_recurring INTEGER DEFAULT 0,
            recurring_pattern TEXT,
            created_at TEXT,
            updated_at TEXT
        )
    ''')
    
    # Create indexes
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_schedule_templates_student ON schedule_templates(student_id)
    ''')
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_schedule_templates_day ON schedule_templates(class_day)
    ''')
    cursor.execute('''
        CREATE INDEX IF NOT EXISTS idx_days_off_date ON days_off(date)
    ''')
    
    conn.commit()
    conn.close()
    print(f"Database initialized: {db_path}")


def get_connection():
    """Get database connection"""
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row  # Return rows as dictionaries
    return conn

