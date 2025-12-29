"""
Import attendance data from Schedule.xlsx
"""

import pandas as pd
import sqlite3
from database import get_connection, init_database
from util import generate_uuid, get_current_timestamp
from datetime import datetime


def find_student_by_name(name):
    """Find student by name (fuzzy match)"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Clean name - handle cases like "Joud/Hayan"
    clean_name = str(name).strip()
    
    # Try exact match first
    cursor.execute('''
        SELECT student_id, first_name, last_name
        FROM students
        WHERE LOWER(TRIM(first_name)) = LOWER(?)
           OR LOWER(TRIM(first_name || ' ' || COALESCE(last_name, ''))) = LOWER(?)
    ''', (clean_name, clean_name))
    
    result = cursor.fetchone()
    if result:
        conn.close()
        return dict(result)
    
    # Try partial match (for cases like "Joud/Hayan" matching "Joud" or "Hayan")
    if '/' in clean_name:
        parts = [p.strip() for p in clean_name.split('/')]
        for part in parts:
            cursor.execute('''
                SELECT student_id, first_name, last_name
                FROM students
                WHERE LOWER(TRIM(first_name)) = LOWER(?)
            ''', (part,))
            result = cursor.fetchone()
            if result:
                conn.close()
                return dict(result)
    
    # Try fuzzy match - name contains or is contained
    cursor.execute('''
        SELECT student_id, first_name, last_name
        FROM students
        WHERE LOWER(TRIM(first_name)) LIKE LOWER(?)
           OR LOWER(?) LIKE LOWER('%' || TRIM(first_name) || '%')
    ''', (f'%{clean_name}%', clean_name))
    
    result = cursor.fetchone()
    conn.close()
    
    if result:
        return dict(result)
    
    return None


def find_teacher_by_name(name):
    """Find teacher by name"""
    if pd.isna(name) or not name:
        return None
    
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT teacher_id, name
        FROM teachers
        WHERE LOWER(TRIM(name)) = LOWER(?)
    ''', (str(name).strip(),))
    
    result = cursor.fetchone()
    conn.close()
    
    if result:
        return dict(result)
    
    return None


def parse_attended(value):
    """Parse attended status"""
    if pd.isna(value):
        return 0
    
    value_str = str(value).strip().lower()
    if value_str in ['yes', 'y', '1', 'true', 'attended']:
        return 1
    return 0


def parse_boolean(value):
    """Parse boolean value"""
    if pd.isna(value):
        return 0
    
    value_str = str(value).strip().lower()
    if value_str in ['yes', 'y', '1', 'true']:
        return 1
    return 0


def import_attendance(excel_file='Old Data/Schedule.xlsx'):
    """Import attendance data from Schedule.xlsx"""
    print(f"Reading attendance data from {excel_file}...")
    
    try:
        df = pd.read_excel(excel_file)
    except Exception as e:
        print(f"Error reading Excel file: {e}")
        return
    
    # Initialize database to ensure table exists
    init_database()
    
    conn = get_connection()
    cursor = conn.cursor()
    
    imported_count = 0
    skipped_count = 0
    errors = []
    
    print(f"\nProcessing {len(df)} rows...")
    
    for idx, row in df.iterrows():
        try:
            # Get student name
            student_name = row.get('Name', '')
            if pd.isna(student_name) or not student_name:
                skipped_count += 1
                continue
            
            # Find student
            student = find_student_by_name(student_name)
            if not student:
                # Create attendance record without student_id (flagged for later linking)
                errors.append(f"Row {idx + 2}: Student '{student_name}' not found - creating unlinked record")
                student_id = None
            else:
                student_id = student['student_id']
            
            # Store original student name for reference
            student_name_original = str(student_name).strip()
            
            # Get class date
            class_date = row.get('Day', '')
            if pd.isna(class_date):
                skipped_count += 1
                continue
            
            # Convert date to string
            if isinstance(class_date, pd.Timestamp):
                class_date_str = class_date.strftime('%Y-%m-%d')
            else:
                class_date_str = str(class_date)
            
            # Get class time
            class_time = row.get('From', '')
            if pd.isna(class_time):
                class_time_str = None
            else:
                if isinstance(class_time, pd.Timestamp):
                    class_time_str = class_time.strftime('%H:%M:%S')
                else:
                    class_time_str = str(class_time)
            
            # Get other fields
            class_name = row.get('Class', '')
            class_name_str = str(class_name) if not pd.isna(class_name) else None
            
            teacher_name = row.get('Teacher', '')
            teacher = None
            if not pd.isna(teacher_name):
                teacher = find_teacher_by_name(teacher_name)
            
            attended = parse_attended(row.get('Attended?', ''))
            skipped_reason = row.get('Skipped Class Reason', '')
            skipped_reason_str = str(skipped_reason) if not pd.isna(skipped_reason) else None
            
            gave_24h_notice = parse_boolean(row.get('Gave us 24 hours heads up', ''))
            credit = parse_boolean(row.get('Credit', ''))
            pay_teacher = parse_boolean(row.get('Pay Teacher', ''))
            
            day_of_student = row.get('Day of student', '')
            day_of_student_str = str(day_of_student) if not pd.isna(day_of_student) else None
            
            week = row.get('Week', '')
            week_str = str(week) if not pd.isna(week) else None
            
            # Check if attendance record already exists
            if student_id:
                cursor.execute('''
                    SELECT attendance_id FROM attendance
                    WHERE student_id = ? AND class_date = ? AND class_time = ?
                ''', (student_id, class_date_str, class_time_str))
            else:
                # For unlinked records, match by date, time, and class_name
                cursor.execute('''
                    SELECT attendance_id FROM attendance
                    WHERE student_id IS NULL AND class_date = ? AND class_time = ? AND class_name = ?
                ''', (class_date_str, class_time_str, class_name_str))
            
            existing = cursor.fetchone()
            
            if existing:
                # Update existing record
                attendance_id = existing['attendance_id']
                now = get_current_timestamp()
                cursor.execute('''
                    UPDATE attendance SET
                        student_id = ?,
                        student_name_original = ?,
                        class_name = ?,
                        teacher_id = ?,
                        attended = ?,
                        skipped_reason = ?,
                        gave_24h_notice = ?,
                        credit = ?,
                        pay_teacher = ?,
                        day_of_student = ?,
                        week = ?,
                        updated_at = ?
                    WHERE attendance_id = ?
                ''', (
                    student_id,
                    student_name_original,
                    class_name_str,
                    teacher['teacher_id'] if teacher else None,
                    attended,
                    skipped_reason_str,
                    gave_24h_notice,
                    credit,
                    pay_teacher,
                    day_of_student_str,
                    week_str,
                    now,
                    attendance_id
                ))
            else:
                # Create new record
                attendance_id = generate_uuid()
                now = get_current_timestamp()
                cursor.execute('''
                    INSERT INTO attendance (
                        attendance_id, student_id, student_name_original, class_date, class_time, class_name,
                        teacher_id, attended, skipped_reason, gave_24h_notice,
                        credit, pay_teacher, day_of_student, week,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    attendance_id,
                    student_id,
                    student_name_original,
                    class_date_str,
                    class_time_str,
                    class_name_str,
                    teacher['teacher_id'] if teacher else None,
                    attended,
                    skipped_reason_str,
                    gave_24h_notice,
                    credit,
                    pay_teacher,
                    day_of_student_str,
                    week_str,
                    now,
                    now
                ))
            
            imported_count += 1
            
        except Exception as e:
            errors.append(f"Row {idx + 2}: {str(e)}")
            skipped_count += 1
            continue
    
    conn.commit()
    conn.close()
    
    print(f"\n{'='*50}")
    print(f"Import complete!")
    print(f"  Imported/Updated: {imported_count}")
    print(f"  Skipped: {skipped_count}")
    if errors:
        print(f"\nErrors ({len(errors)}):")
        for error in errors[:10]:  # Show first 10 errors
            print(f"  - {error}")
        if len(errors) > 10:
            print(f"  ... and {len(errors) - 10} more errors")


if __name__ == '__main__':
    import_attendance()

