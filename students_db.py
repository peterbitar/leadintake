"""
Student parsing and deduplication logic using SQLite
"""

from database import get_connection
from util import normalize_name, get_current_timestamp, generate_uuid
from students import parse_students_from_raw_row


def find_existing_student(parent_id, first_name, last_name):
    """
    Find existing student by parent and normalized name
    
    Args:
        parent_id: Parent ID
        first_name: Student first name
        last_name: Student last name (optional)
    
    Returns:
        Student dictionary or None if not found
    """
    conn = get_connection()
    cursor = conn.cursor()
    
    normalized_first_name = normalize_name(first_name or '')
    normalized_last_name = normalize_name(last_name or '')
    
    # Match by parent and normalized first name
    cursor.execute('''
        SELECT * FROM students 
        WHERE parent_id = ? 
        AND LOWER(TRIM(first_name)) = ?
    ''', (parent_id, normalized_first_name))
    
    row = cursor.fetchone()
    if row:
        row_dict = dict(row)
        # If both have last names, they must match
        if normalized_last_name:
            row_last_name = normalize_name(row_dict.get('last_name', '') or '')
            if row_last_name and normalized_last_name != row_last_name:
                conn.close()
                return None
        conn.close()
        return row_dict
    
    conn.close()
    return None


def upsert_student(student_data):
    """
    Upsert a student record
    
    Args:
        student_data: Dictionary with student data
    
    Returns:
        student_id string
    """
    existing = find_existing_student(
        student_data.get('parentId', ''),
        student_data.get('firstName', ''),
        student_data.get('lastName', '')
    )
    
    now = get_current_timestamp()
    conn = get_connection()
    cursor = conn.cursor()
    
    if existing:
        # Update existing student
        student_id = existing['student_id']
        cursor.execute('''
            UPDATE students SET
                first_name = COALESCE(?, first_name),
                last_name = COALESCE(?, last_name),
                age_text = COALESCE(?, age_text),
                age_years = COALESCE(?, age_years),
                program_interest = COALESCE(?, program_interest),
                updated_at = ?
            WHERE student_id = ?
        ''', (
            student_data.get('firstName') or None,
            student_data.get('lastName') or None,
            student_data.get('ageText') or None,
            student_data.get('ageYears'),
            student_data.get('programInterest') or None,
            now,
            student_id
        ))
    else:
        # Create new student
        student_id = generate_uuid()
        cursor.execute('''
            INSERT INTO students (
                student_id, parent_id, first_name, last_name, age_text, 
                age_years, program_interest, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            student_id,
            student_data.get('parentId', ''),
            student_data.get('firstName', ''),
            student_data.get('lastName', ''),
            student_data.get('ageText', ''),
            student_data.get('ageYears'),
            student_data.get('programInterest', ''),
            now,
            now
        ))
    
    conn.commit()
    conn.close()
    return student_id

