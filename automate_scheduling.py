"""
Automate scheduling - create attendance records from templates and handle days off
"""

import sqlite3
from datetime import datetime, timedelta
from database import get_connection, init_database
from util import generate_uuid, get_current_timestamp


def get_day_name(date_str):
    """Get day name from date string (e.g., 'Monday')"""
    try:
        date_obj = datetime.strptime(date_str, '%Y-%m-%d')
        return date_obj.strftime('%A')
    except:
        return None


def is_day_off(date_str):
    """Check if a date is marked as a day off"""
    from database import get_connection
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('SELECT day_off_id FROM days_off WHERE date = ?', (date_str,))
    result = cursor.fetchone()
    conn.close()
    
    return result is not None


def create_attendance_from_template(template, date_str):
    """Create attendance record from schedule template"""
    from database import get_connection
    conn = get_connection()
    cursor = conn.cursor()
    
    # Check if attendance already exists
    cursor.execute('''
        SELECT attendance_id FROM attendance
        WHERE student_id = ? AND class_date = ? AND class_time = ?
    ''', (template['student_id'], date_str, template['class_time']))
    
    if cursor.fetchone():
        conn.close()
        return None  # Already exists
    
    # Create attendance record
    attendance_id = generate_uuid()
    now = get_current_timestamp()
    
    cursor.execute('''
        INSERT INTO attendance (
            attendance_id, student_id, student_name_original, class_date, class_time, class_name,
            teacher_id, attended, attendance_status, skipped_reason, gave_24h_notice,
            credit, pay_teacher, day_of_student, week, notes,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        attendance_id,
        template['student_id'],
        None,  # Will be filled from student name
        date_str,
        template['class_time'],
        template['class_name'],
        template['teacher_id'],
        0,  # Not attended yet (can be updated later)
        'TBD',  # Default status
        None,
        0,
        0,
        0,
        None,
        None,
        template.get('notes'),
        now,
        now
    ))
    
    conn.commit()
    conn.close()
    return attendance_id


def generate_attendance_for_date_range(start_date, end_date, process_past=True):
    """Generate attendance records from schedule templates for a date range"""
    from database import get_connection
    conn = get_connection()
    cursor = conn.cursor()
    
    # Get all active schedule templates for active students only
    # A student is active if they have at least one active subscription
    cursor.execute('''
        SELECT st.*
        FROM schedule_templates st
        JOIN students s ON st.student_id = s.student_id
        WHERE st.is_active = 1
        AND (st.start_date IS NULL OR st.start_date <= ?)
        AND (st.end_date IS NULL OR st.end_date >= ?)
        AND EXISTS (
            SELECT 1 FROM subscriptions sub
            WHERE sub.student_id = s.student_id
            AND sub.pipeline_stage = 'active'
            AND sub.is_trial = 0
        )
    ''', (end_date, start_date))
    
    templates = [dict(row) for row in cursor.fetchall()]
    
    if not templates:
        conn.close()
        return {
            'created': 0, 
            'skipped': 0, 
            'errors': [],
            'debug_info': f'No active schedule templates found for date range {start_date} to {end_date}'
        }
    
    # Generate dates in range
    start = datetime.strptime(start_date, '%Y-%m-%d')
    end = datetime.strptime(end_date, '%Y-%m-%d')
    
    created_count = 0
    skipped_count = 0
    errors = []
    debug_info = []
    
    # Track which days have templates
    template_days = set(t['class_day'].lower() for t in templates)
    debug_info.append(f'Found {len(templates)} templates for days: {", ".join(sorted(template_days))}')
    
    current_date = start
    days_processed = 0
    days_skipped_off = 0
    days_skipped_past = 0
    days_no_match = 0
    
    while current_date <= end:
        date_str = current_date.strftime('%Y-%m-%d')
        day_name = current_date.strftime('%A')
        days_processed += 1
        
        # Skip if it's a day off
        if is_day_off(date_str):
            days_skipped_off += 1
            current_date += timedelta(days=1)
            continue
        
        # Skip past dates if process_past is False
        # Compare date objects, not datetime objects
        today = datetime.now().date()
        if not process_past and current_date.date() < today:
            days_skipped_past += 1
            current_date += timedelta(days=1)
            continue
        
        # Find templates matching this day
        matched = False
        for template in templates:
            if template['class_day'].lower() == day_name.lower():
                matched = True
                try:
                    result = create_attendance_from_template(template, date_str)
                    if result:
                        created_count += 1
                    else:
                        skipped_count += 1  # Already exists
                except Exception as e:
                    errors.append(f"Error creating attendance for {date_str}: {str(e)}")
        
        if not matched:
            days_no_match += 1
        
        current_date += timedelta(days=1)
    
    # Add debug info
    debug_info.append(f'Days in range: {days_processed}')
    debug_info.append(f'Days skipped (day off): {days_skipped_off}')
    debug_info.append(f'Days skipped (past): {days_skipped_past}')
    debug_info.append(f'Days with no matching templates: {days_no_match}')
    
    conn.close()
    return {
        'created': created_count,
        'skipped': skipped_count,
        'errors': errors,
        'debug_info': '; '.join(debug_info)
    }


def mark_past_dates_as_attended(student_id=None, date_cutoff=None):
    """Mark past attendance records as attended (if they were scheduled)"""
    from database import get_connection
    conn = get_connection()
    cursor = conn.cursor()
    
    today = datetime.now().date()
    if date_cutoff:
        cutoff = datetime.strptime(date_cutoff, '%Y-%m-%d').date()
    else:
        cutoff = today
    
    query = '''
        UPDATE attendance
        SET attended = 1, updated_at = ?
        WHERE class_date < ?
        AND attended = 0
        AND student_id IS NOT NULL
    '''
    params = [get_current_timestamp(), cutoff.isoformat()]
    
    if student_id:
        query += ' AND student_id = ?'
        params.append(student_id)
    
    cursor.execute(query, params)
    conn.commit()
    updated_count = cursor.rowcount
    
    conn.close()
    return updated_count


def create_schedule_templates_from_students():
    """Create schedule templates from students' active subscriptions with class_day and class_time"""
    from database import get_connection
    conn = get_connection()
    cursor = conn.cursor()
    
    # Get all active subscriptions with schedules (class_day and class_time)
    cursor.execute('''
        SELECT DISTINCT
            sub.student_id,
            sub.class_day,
            sub.class_time,
            sub.service_code,
            sub.teacher_id,
            s.first_name || ' ' || COALESCE(s.last_name, '') as student_name
        FROM subscriptions sub
        JOIN students s ON sub.student_id = s.student_id
        WHERE sub.pipeline_stage = 'active'
        AND sub.is_trial = 0
        AND sub.class_day IS NOT NULL
        AND sub.class_time IS NOT NULL
        AND sub.class_day != ''
        AND sub.class_time != ''
        AND EXISTS (
            SELECT 1 FROM students s2
            WHERE s2.student_id = sub.student_id
        )
    ''')
    
    subscriptions = [dict(row) for row in cursor.fetchall()]
    
    if not subscriptions:
        conn.close()
        return {'created': 0, 'skipped': 0, 'message': 'No active subscriptions with schedules found'}
    
    created_count = 0
    skipped_count = 0
    
    for sub in subscriptions:
        # Check if template already exists for this subscription
        cursor.execute('''
            SELECT template_id FROM schedule_templates
            WHERE student_id = ?
            AND class_day = ?
            AND class_time = ?
            AND subscription_id IS NULL
        ''', (sub['student_id'], sub['class_day'], sub['class_time']))
        
        if cursor.fetchone():
            skipped_count += 1
            continue
        
        # Create template
        template_id = generate_uuid()
        now = get_current_timestamp()
        
        cursor.execute('''
            INSERT INTO schedule_templates (
                template_id, student_id, subscription_id, class_day, class_time,
                class_name, teacher_id, duration_min, is_active,
                start_date, end_date, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            template_id,
            sub['student_id'],
            None,  # subscription_id - we'll link it later if needed
            sub['class_day'],
            sub['class_time'],
            sub.get('service_code', ''),
            sub.get('teacher_id'),
            60,  # Default duration
            1,  # Active
            None,  # start_date
            None,  # end_date
            f"Auto-created from subscription: {sub.get('student_name', '')}",
            now,
            now
        ))
        
        created_count += 1
    
    conn.commit()
    conn.close()
    
    return {
        'created': created_count,
        'skipped': skipped_count,
        'message': f'Created {created_count} templates, skipped {skipped_count} existing'
    }


def auto_schedule_all():
    """Automatically schedule all active templates for next 3 months"""
    today = datetime.now().date()
    end_date = (today + timedelta(days=90)).isoformat()
    
    result = generate_attendance_for_date_range(
        today.isoformat(),
        end_date,
        process_past=False
    )
    
    return result


if __name__ == '__main__':
    import sys
    
    if len(sys.argv) > 1:
        command = sys.argv[1]
        
        if command == 'generate':
            # Generate for date range
            start = sys.argv[2] if len(sys.argv) > 2 else datetime.now().date().isoformat()
            end = sys.argv[3] if len(sys.argv) > 3 else (datetime.now() + timedelta(days=30)).date().isoformat()
            result = generate_attendance_for_date_range(start, end, process_past=False)
            print(f"Created: {result['created']}, Skipped: {result['skipped']}")
        
        elif command == 'mark-past':
            # Mark past dates as attended
            cutoff = sys.argv[2] if len(sys.argv) > 2 else None
            count = mark_past_dates_as_attended(date_cutoff=cutoff)
            print(f"Marked {count} past records as attended")
        
        elif command == 'auto':
            # Auto-schedule next 3 months
            result = auto_schedule_all()
            print(f"Auto-scheduled: {result['created']} records created, {result['skipped']} skipped")
    else:
        print("Usage:")
        print("  python3 automate_scheduling.py generate [start_date] [end_date]")
        print("  python3 automate_scheduling.py mark-past [cutoff_date]")
        print("  python3 automate_scheduling.py auto")

