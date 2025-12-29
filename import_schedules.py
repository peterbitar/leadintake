"""
Import class day, time, and teacher from Clients.xlsx
"""

import pandas as pd
import sqlite3
import os
from database import get_connection
from util import normalize_name, generate_uuid, get_current_timestamp
from datetime import datetime

def import_schedules_from_excel():
    """Import class day and time from Clients.xlsx"""
    file_path = 'Old Data/Clients.xlsx'
    
    if not os.path.exists(file_path):
        print(f"Error: File not found: {file_path}")
        return
    
    print("Reading Excel file...")
    df = pd.read_excel(file_path)
    print(f"Found {len(df)} rows")
    
    # Find schedule columns - look for "Schedule Day", "Schedule Time", and "Teacher"
    day_col = None
    time_col = None
    teacher_col = None
    
    for col in df.columns:
        col_str = str(col).strip()
        col_lower = col_str.lower()
        
        # Skip formula columns
        if col_str.startswith('=') or 'DATE(' in col_str or 'MATCH(' in col_str:
            continue
            
        if 'schedule' in col_lower and 'day' in col_lower:
            day_col = col
        elif 'schedule' in col_lower and 'time' in col_lower:
            time_col = col
        elif 'teacher' in col_lower:
            teacher_col = col
        elif col_lower == 'day' and not day_col:
            day_col = col
        elif col_lower == 'time' and not time_col:
            time_col = col
    
    print(f"\nUsing columns:")
    print(f"  Day: {day_col}")
    print(f"  Time: {time_col}")
    print(f"  Teacher: {teacher_col}")
    
    if not day_col and not time_col and not teacher_col:
        print("\n⚠ Could not find schedule columns automatically.")
        print("Please specify column names or positions.")
        return
    
    # Also need student name column
    name_col = None
    for col in df.columns:
        col_lower = str(col).lower()
        if col_lower in ['name', 'student', 'student name', 'child', 'child name']:
            name_col = col
            break
    
    if not name_col:
        # Try 'Name' column
        if 'Name' in df.columns:
            name_col = 'Name'
    
    if not name_col:
        print("⚠ Could not find student name column")
        return
    
    print(f"  Name: {name_col}")
    
    conn = get_connection()
    cursor = conn.cursor()
    
    updated_count = 0
    not_found_count = 0
    
    print("\n" + "=" * 60)
    print("Importing schedules...")
    
    for idx, row in df.iterrows():
        student_name = str(row[name_col]).strip() if pd.notna(row[name_col]) else None
        if not student_name or student_name.lower() in ['nan', 'none', '']:
            continue
        
        # Check if student is active (if Status column exists)
        status_col = None
        for col in df.columns:
            if str(col).lower() == 'status':
                status_col = col
                break
        
        # Only import for active students if status column exists
        if status_col:
            status = str(row[status_col]).strip() if pd.notna(row[status_col]) else None
            if status and status.lower() != 'active':
                continue  # Skip non-active students
        
        class_day = str(row[day_col]).strip() if day_col and pd.notna(row[day_col]) else None
        class_time = str(row[time_col]).strip() if time_col and pd.notna(row[time_col]) else None
        teacher = str(row[teacher_col]).strip() if teacher_col and pd.notna(row[teacher_col]) else None
        
        if not class_day and not class_time and not teacher:
            continue
        
        # Clean up values
        if class_day and class_day.lower() in ['nan', 'none', '']:
            class_day = None
        if class_time and class_time.lower() in ['nan', 'none', '']:
            class_time = None
        if teacher and teacher.lower() in ['nan', 'none', '']:
            teacher = None
        
        # Find student by name (fuzzy match)
        # Split name into first and last
        name_parts = student_name.split(maxsplit=1)
        first_name = name_parts[0] if name_parts else student_name
        last_name = name_parts[1] if len(name_parts) > 1 else None
        
        # Normalize for matching
        normalized_first = normalize_name(first_name)
        
        # Try exact match first
        if last_name:
            normalized_last = normalize_name(last_name)
            cursor.execute('''
                SELECT student_id, first_name, last_name FROM students
                WHERE LOWER(TRIM(first_name)) = ? AND LOWER(TRIM(last_name)) = ?
            ''', (normalized_first, normalized_last))
        else:
            cursor.execute('''
                SELECT student_id, first_name, last_name FROM students
                WHERE LOWER(TRIM(first_name)) = ?
            ''', (normalized_first,))
        
        student = cursor.fetchone()
        
        if not student:
            # Try fuzzy match - just first name
            cursor.execute('''
                SELECT student_id, first_name, last_name FROM students
                WHERE LOWER(TRIM(first_name)) = ?
                LIMIT 1
            ''', (normalized_first,))
            student = cursor.fetchone()
        
        if student:
            student_id = student['student_id']
            # Convert time to string if it's a datetime.time object
            if isinstance(class_time, pd.Timestamp):
                class_time = class_time.strftime('%I:%M %p') if pd.notna(class_time) else None
            elif hasattr(class_time, 'strftime'):
                # datetime.time object
                class_time = class_time.strftime('%I:%M %p')
            elif class_time and isinstance(class_time, str):
                # Try to parse and format if it's a time string
                try:
                    from datetime import datetime as dt
                    if ':' in class_time:
                        # Parse time string
                        time_parts = class_time.split(':')
                        if len(time_parts) >= 2:
                            hour = int(time_parts[0])
                            minute = int(time_parts[1].split()[0] if ' ' in time_parts[1] else time_parts[1])
                            time_obj = dt.strptime(f"{hour:02d}:{minute:02d}", "%H:%M").time()
                            class_time = time_obj.strftime('%I:%M %p')
                except:
                    pass  # Keep original if parsing fails
            
            # Create or get teacher_id if teacher name is provided
            teacher_id = None
            if teacher:
                # Check if teacher exists
                cursor.execute('SELECT teacher_id FROM teachers WHERE name = ?', (teacher,))
                existing_teacher = cursor.fetchone()
                
                if existing_teacher:
                    teacher_id = existing_teacher['teacher_id']
                else:
                    # Create new teacher
                    teacher_id = generate_uuid()
                    now = get_current_timestamp()
                    cursor.execute('''
                        INSERT INTO teachers (teacher_id, name, created_at, updated_at)
                        VALUES (?, ?, ?, ?)
                    ''', (teacher_id, teacher, now, now))
            
            # Update schedule and teacher_id
            cursor.execute('''
                UPDATE students
                SET class_day = COALESCE(?, class_day),
                    class_time = COALESCE(?, class_time),
                    teacher_id = COALESCE(?, teacher_id),
                    updated_at = ?
                WHERE student_id = ?
            ''', (class_day, class_time, teacher_id, datetime.utcnow().isoformat() + 'Z', student_id))
            
            updated_count += 1
            student_dict = dict(student)
            last_name = student_dict.get('last_name') or ''
            schedule_info = []
            if class_day:
                schedule_info.append(class_day)
            if class_time:
                schedule_info.append(class_time)
            if teacher:
                schedule_info.append(f"Teacher: {teacher}")
            schedule_str = " | ".join(schedule_info) if schedule_info else "updated"
            print(f"  ✓ {student_dict['first_name']} {last_name}: {schedule_str}")
        else:
            not_found_count += 1
            print(f"  ✗ Not found: {student_name}")
    
    conn.commit()
    conn.close()
    
    print("\n" + "=" * 60)
    print(f"Import complete!")
    print(f"  Updated: {updated_count}")
    print(f"  Not found: {not_found_count}")

if __name__ == '__main__':
    import os
    import_schedules_from_excel()

