"""
Migrate teacher data from students.teacher (text) to teachers table
"""

import sqlite3
from database import get_connection
from util import get_current_timestamp, generate_uuid

def migrate_teachers():
    """Migrate teacher names from students table to teachers table"""
    conn = get_connection()
    cursor = conn.cursor()
    
    print("Migrating teachers...")
    print("=" * 60)
    
    # Get all unique teacher names from students
    cursor.execute("SELECT DISTINCT teacher FROM students WHERE teacher IS NOT NULL AND teacher != ''")
    teacher_names = cursor.fetchall()
    
    print(f"Found {len(teacher_names)} unique teachers")
    
    # Create teachers in teachers table
    teacher_map = {}  # Maps teacher name to teacher_id
    created_count = 0
    
    for row in teacher_names:
        teacher_name = row['teacher'].strip()
        if not teacher_name:
            continue
        
        # Check if teacher already exists
        cursor.execute("SELECT teacher_id FROM teachers WHERE name = ?", (teacher_name,))
        existing = cursor.fetchone()
        
        if existing:
            teacher_id = existing['teacher_id']
            print(f"  ✓ Teacher already exists: {teacher_name} (ID: {teacher_id})")
        else:
            # Create new teacher
            teacher_id = generate_uuid()
            now = get_current_timestamp()
            cursor.execute('''
                INSERT INTO teachers (teacher_id, name, created_at, updated_at)
                VALUES (?, ?, ?, ?)
            ''', (teacher_id, teacher_name, now, now))
            created_count += 1
            print(f"  + Created teacher: {teacher_name} (ID: {teacher_id})")
        
        teacher_map[teacher_name] = teacher_id
    
    # Add teacher_id column to students if it doesn't exist
    try:
        cursor.execute("ALTER TABLE students ADD COLUMN teacher_id TEXT")
        print("\n✓ Added teacher_id column to students table")
    except sqlite3.OperationalError as e:
        if "duplicate column" in str(e).lower():
            print("\n⚠ teacher_id column already exists")
        else:
            raise
    
    # Update students to use teacher_id instead of teacher name
    print("\nUpdating students with teacher_id...")
    updated_count = 0
    
    cursor.execute("SELECT student_id, teacher FROM students WHERE teacher IS NOT NULL AND teacher != ''")
    students = cursor.fetchall()
    
    for student in students:
        teacher_name = student['teacher'].strip()
        if teacher_name in teacher_map:
            teacher_id = teacher_map[teacher_name]
            cursor.execute('''
                UPDATE students
                SET teacher_id = ?
                WHERE student_id = ?
            ''', (teacher_id, student['student_id']))
            updated_count += 1
    
    conn.commit()
    print(f"✓ Updated {updated_count} students with teacher_id")
    
    # Optionally, we can keep the teacher column for backward compatibility
    # or remove it later. For now, we'll keep both.
    
    conn.close()
    
    print("\n" + "=" * 60)
    print(f"Migration complete!")
    print(f"  Created teachers: {created_count}")
    print(f"  Updated students: {updated_count}")
    print(f"  Total teachers: {len(teacher_map)}")

if __name__ == '__main__':
    migrate_teachers()

