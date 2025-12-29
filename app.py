"""
Simple web UI for managing clients, students, and subscriptions
"""

from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from database import get_connection, init_database
from util import format_time
import sqlite3
from datetime import datetime
import os
import config

# Try to import openai, handle if not installed
try:
    import openai
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False
    print("Warning: openai package not installed. Run: pip install openai")

app = Flask(__name__)
app.secret_key = 'your-secret-key-change-in-production'  # For flash messages

# Initialize OpenAI client (supports both old and new API structure)
openai_client = None
if OPENAI_AVAILABLE:
    api_key = config.OPENAI_API_KEY or os.environ.get('OPENAI_API_KEY')
    if api_key:
        config.OPENAI_API_KEY = api_key
        # Try to initialize new client structure (OpenAI 1.0+)
        try:
            openai_client = openai.OpenAI(api_key=api_key)
        except AttributeError:
            # Fall back to old structure
            openai.api_key = api_key
            openai_client = openai


@app.route('/')
def index():
    """Home page - shows list of parents/clients"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Get all parents with student and subscription counts
    # Exclude: 1) active trials, 2) trials that have been upgraded (student has active service)
    cursor.execute('''
        SELECT 
            p.*,
            COUNT(DISTINCT s.student_id) as student_count,
            COUNT(DISTINCT CASE 
                WHEN sub.subscription_id IS NULL THEN NULL
                WHEN sub.is_trial = 1 AND sub.pipeline_stage = 'active' THEN NULL
                WHEN sub.is_trial = 1 AND EXISTS (
                    SELECT 1 FROM subscriptions active_sub
                    WHERE active_sub.student_id = sub.student_id
                    AND active_sub.is_trial = 0
                    AND active_sub.instrument = sub.instrument
                    AND active_sub.duration_min = sub.duration_min
                    AND active_sub.pipeline_stage = 'active'
                ) THEN NULL
                ELSE sub.subscription_id
            END) as subscription_count
        FROM parents p
        LEFT JOIN students s ON p.parent_id = s.parent_id
        LEFT JOIN subscriptions sub ON s.student_id = sub.student_id
        GROUP BY p.parent_id
        ORDER BY p.created_at DESC
    ''')
    
    parents = []
    for row in cursor.fetchall():
        parents.append(dict(row))
    
    conn.close()
    return render_template('index.html', parents=parents)


@app.route('/parent/<parent_id>')
def view_parent(parent_id):
    """View parent details with students and subscriptions"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Get parent
    cursor.execute('SELECT * FROM parents WHERE parent_id = ?', (parent_id,))
    parent = cursor.fetchone()
    if not parent:
        return "Parent not found", 404
    
    parent = dict(parent)
    
    # Get students for this parent
    # Include: 1) students where parent_id matches, 2) students where student_id = parent_id (student is parent)
    # Also include students where parent_id = student_id (student is their own parent) and student_id matches
    # Count subscriptions but exclude: 1) active trials, 2) trials that have been upgraded
    # Also join with teachers table to get teacher name
    cursor.execute('''
        SELECT s.*, 
               t.name as teacher_name,
               COUNT(DISTINCT CASE 
                   WHEN sub.subscription_id IS NULL THEN NULL
                   WHEN sub.is_trial = 1 
                        AND sub.pipeline_stage = 'active' 
                        AND EXISTS (
                            SELECT 1 FROM subscriptions active_sub
                            WHERE active_sub.student_id = sub.student_id
                            AND active_sub.is_trial = 0
                            AND active_sub.instrument = sub.instrument
                            AND active_sub.duration_min = sub.duration_min
                            AND active_sub.pipeline_stage = 'active'
                        ) THEN NULL
                   ELSE sub.subscription_id
               END) as subscription_count
        FROM students s
        LEFT JOIN teachers t ON s.teacher_id = t.teacher_id
        LEFT JOIN subscriptions sub ON s.student_id = sub.student_id
        WHERE s.parent_id = ? 
           OR s.student_id = ?
           OR (s.parent_id = s.student_id AND EXISTS (
               SELECT 1 FROM parents p 
               WHERE p.parent_id = ? 
               AND (LOWER(TRIM(p.first_name)) = LOWER(TRIM(s.first_name))
                    OR p.parent_id = s.student_id)
           ))
        GROUP BY s.student_id
        ORDER BY s.created_at
    ''', (parent_id, parent_id, parent_id))
    
    students = []
    for row in cursor.fetchall():
        student = dict(row)
        # Format time consistently
        if 'class_time' in student:
            student['class_time'] = format_time(student.get('class_time'))
        students.append(student)
    
    # Get all teachers for the dropdown
    cursor.execute('SELECT * FROM teachers ORDER BY name')
    teachers = [dict(row) for row in cursor.fetchall()]
    
    # Get all subscriptions for students of this parent, with student names
    # Exclude: 1) active trials (upgraded), 2) trials that have been upgraded (student has active service)
    # Also include subscriptions for students where student_id = parent_id (student-as-parent)
    student_ids = [s['student_id'] for s in students]
    subscriptions = []
    if student_ids:
        placeholders = ','.join(['?'] * len(student_ids))
        cursor.execute(f'''
            SELECT sub.*, s.first_name as student_first_name, s.last_name as student_last_name
            FROM subscriptions sub
            JOIN students s ON sub.student_id = s.student_id
            WHERE sub.student_id IN ({placeholders})
            AND NOT (
                sub.is_trial = 1 
                AND sub.pipeline_stage = 'active'
                AND EXISTS (
                    SELECT 1 FROM subscriptions active_sub
                    WHERE active_sub.student_id = sub.student_id
                    AND active_sub.is_trial = 0
                    AND active_sub.instrument = sub.instrument
                    AND active_sub.duration_min = sub.duration_min
                    AND active_sub.pipeline_stage = 'active'
                )
            )
            ORDER BY s.first_name, sub.created_at DESC
        ''', student_ids)
        subscriptions = []
        for row in cursor.fetchall():
            subscription = dict(row)
            # Format time consistently
            if 'class_time' in subscription:
                subscription['class_time'] = format_time(subscription.get('class_time'))
            subscriptions.append(subscription)
        
        # Add active trials as regular services (only if no active regular service exists)
        # Note: We only show active trials that have been upgraded, not all active trials
        cursor.execute(f'''
            SELECT sub.*, s.first_name as student_first_name, s.last_name as student_last_name
            FROM subscriptions sub
            JOIN students s ON sub.student_id = s.student_id
            WHERE sub.student_id IN ({placeholders})
            AND sub.is_trial = 1
            AND sub.pipeline_stage = 'active'
            AND NOT EXISTS (
                SELECT 1 FROM subscriptions active_sub
                WHERE active_sub.student_id = sub.student_id
                AND active_sub.is_trial = 0
                AND active_sub.instrument = sub.instrument
                AND active_sub.duration_min = sub.duration_min
                AND active_sub.pipeline_stage = 'active'
            )
            ORDER BY s.first_name, sub.created_at DESC
        ''', student_ids)
        active_trials = []
        for row in cursor.fetchall():
            trial = dict(row)
            # Format time consistently
            if 'class_time' in trial:
                trial['class_time'] = format_time(trial.get('class_time'))
            # Convert trial to regular service for display
            trial['is_trial'] = 0
            trial['service_code'] = trial['service_code'].replace('trial_', '')
            trial['pipeline_stage'] = 'active'
            active_trials.append(trial)
        subscriptions.extend(active_trials)
    else:
        # No students found - check if there are subscriptions that might be linked to this parent
        # This handles edge cases where students might be missing but subscriptions exist
        # Check subscriptions where student's parent_id matches, or student_id matches parent_id
        cursor.execute('''
            SELECT sub.*, s.first_name as student_first_name, s.last_name as student_last_name
            FROM subscriptions sub
            JOIN students s ON sub.student_id = s.student_id
            WHERE (s.parent_id = ? OR s.student_id = ?)
            AND NOT (
                sub.is_trial = 1 
                AND sub.pipeline_stage = 'active'
                AND EXISTS (
                    SELECT 1 FROM subscriptions active_sub
                    WHERE active_sub.student_id = sub.student_id
                    AND active_sub.is_trial = 0
                    AND active_sub.instrument = sub.instrument
                    AND active_sub.duration_min = sub.duration_min
                    AND active_sub.pipeline_stage = 'active'
                )
            )
            ORDER BY s.first_name, sub.created_at DESC
        ''', (parent_id, parent_id))
        subscriptions = []
        for row in cursor.fetchall():
            subscription = dict(row)
            # Format time consistently
            if 'class_time' in subscription:
                subscription['class_time'] = format_time(subscription.get('class_time'))
            subscriptions.append(subscription)
        
        # Add active trials
        cursor.execute('''
            SELECT sub.*, s.first_name as student_first_name, s.last_name as student_last_name
            FROM subscriptions sub
            JOIN students s ON sub.student_id = s.student_id
            WHERE (s.parent_id = ? OR s.student_id = ?)
            AND sub.is_trial = 1
            AND sub.pipeline_stage = 'active'
            AND NOT EXISTS (
                SELECT 1 FROM subscriptions active_sub
                WHERE active_sub.student_id = sub.student_id
                AND active_sub.is_trial = 0
                AND active_sub.instrument = sub.instrument
                AND active_sub.duration_min = sub.duration_min
                AND active_sub.pipeline_stage = 'active'
            )
            ORDER BY s.first_name, sub.created_at DESC
        ''', (parent_id, parent_id))
        active_trials = []
        for row in cursor.fetchall():
            trial = dict(row)
            # Format time consistently
            if 'class_time' in trial:
                trial['class_time'] = format_time(trial.get('class_time'))
            trial['is_trial'] = 0
            trial['service_code'] = trial['service_code'].replace('trial_', '')
            trial['pipeline_stage'] = 'active'
            active_trials.append(trial)
        subscriptions.extend(active_trials)
    
    # Get subscriptions for split modal (need full list with student_id)
    # We already have subscriptions, but need to ensure student_id is included
    for sub in subscriptions:
        if 'student_id' not in sub:
            # Get student_id from the subscription
            cursor.execute('SELECT student_id FROM subscriptions WHERE subscription_id = ?', (sub['subscription_id'],))
            student_row = cursor.fetchone()
            if student_row:
                sub['student_id'] = student_row['student_id']
    
    conn.close()
    return render_template('parent.html', parent=parent, students=students, subscriptions=subscriptions, teachers=teachers)


@app.route('/student/<student_id>')
def view_student(student_id):
    """View student details with subscriptions"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Get student
    cursor.execute('SELECT * FROM students WHERE student_id = ?', (student_id,))
    student = cursor.fetchone()
    if not student:
        return "Student not found", 404
    
    student = dict(student)
    
    # Get parent
    cursor.execute('SELECT * FROM parents WHERE parent_id = ?', (student['parent_id'],))
    parent = dict(cursor.fetchone())
    
    # Get subscriptions
    # Exclude: 1) active trials (upgraded), 2) trials that have been upgraded (student has active service)
    cursor.execute('''
        SELECT sub.* FROM subscriptions sub
        WHERE sub.student_id = ?
        AND NOT (sub.is_trial = 1 AND sub.pipeline_stage = 'active')
        AND NOT (
            sub.is_trial = 1 
            AND EXISTS (
                SELECT 1 FROM subscriptions active_sub
                WHERE active_sub.student_id = sub.student_id
                AND active_sub.is_trial = 0
                AND active_sub.instrument = sub.instrument
                AND active_sub.duration_min = sub.duration_min
                AND active_sub.pipeline_stage = 'active'
            )
        )
        ORDER BY sub.created_at DESC
    ''', (student_id,))
    
    subscriptions = [dict(row) for row in cursor.fetchall()]
    
    # If student has active trial (and no active regular service), show it as the regular service
    cursor.execute('''
        SELECT * FROM subscriptions 
        WHERE student_id = ?
        AND is_trial = 1
        AND pipeline_stage = 'active'
        AND NOT EXISTS (
            SELECT 1 FROM subscriptions active_sub
            WHERE active_sub.student_id = subscriptions.student_id
            AND active_sub.is_trial = 0
            AND active_sub.instrument = subscriptions.instrument
            AND active_sub.duration_min = subscriptions.duration_min
            AND active_sub.pipeline_stage = 'active'
        )
        ORDER BY created_at DESC
    ''', (student_id,))
    
    active_trials = [dict(row) for row in cursor.fetchall()]
    for trial in active_trials:
        # Convert trial to regular service for display
        trial['is_trial'] = 0
        trial['service_code'] = trial['service_code'].replace('trial_', '')
        trial['pipeline_stage'] = 'active'
        subscriptions.append(trial)
    
    conn.close()
    return render_template('student.html', student=student, parent=parent, subscriptions=subscriptions)


@app.route('/api/parents')
def api_parents():
    """API endpoint for parents list"""
    conn = get_connection()
    cursor = conn.cursor()
    
    search = request.args.get('search', '').strip()
    
    if search:
        cursor.execute('''
            SELECT p.*, 
                   COUNT(DISTINCT s.student_id) as student_count
            FROM parents p
            LEFT JOIN students s ON p.parent_id = s.parent_id
            WHERE p.first_name LIKE ? OR p.last_name LIKE ? OR p.primary_email LIKE ? OR p.primary_phone_e164 LIKE ?
            GROUP BY p.parent_id
            ORDER BY p.created_at DESC
        ''', (f'%{search}%', f'%{search}%', f'%{search}%', f'%{search}%'))
    else:
        cursor.execute('''
            SELECT p.*, 
                   COUNT(DISTINCT s.student_id) as student_count
            FROM parents p
            LEFT JOIN students s ON p.parent_id = s.parent_id
            GROUP BY p.parent_id
            ORDER BY p.created_at DESC
        ''')
    
    parents = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(parents)


@app.route('/api/subscriptions')
def api_subscriptions():
    """API endpoint for subscriptions"""
    conn = get_connection()
    cursor = conn.cursor()
    
    pipeline_stage = request.args.get('pipeline_stage', '')
    
    if pipeline_stage:
        cursor.execute('''
            SELECT sub.*, s.first_name as student_first_name, s.last_name as student_last_name,
                   p.first_name as parent_first_name, p.last_name as parent_last_name
            FROM subscriptions sub
            JOIN students s ON sub.student_id = s.student_id
            JOIN parents p ON s.parent_id = p.parent_id
            WHERE sub.pipeline_stage = ?
            ORDER BY sub.created_at DESC
        ''', (pipeline_stage,))
    else:
        cursor.execute('''
            SELECT sub.*, s.first_name as student_first_name, s.last_name as student_last_name,
                   p.first_name as parent_first_name, p.last_name as parent_last_name
            FROM subscriptions sub
            JOIN students s ON sub.student_id = s.student_id
            JOIN parents p ON s.parent_id = p.parent_id
            ORDER BY sub.created_at DESC
        ''')
    
    subscriptions = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(subscriptions)


@app.route('/api/parent/<parent_id>', methods=['PUT'])
def update_parent(parent_id):
    """Update parent information"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    
    # Build update query dynamically based on provided fields
    updates = []
    values = []
    
    allowed_fields = ['first_name', 'last_name', 'primary_phone_e164', 'primary_email', 
                      'preferred_channel', 'language', 'postal_code', 'status']
    
    for field in allowed_fields:
        if field in data:
            updates.append(f"{field} = ?")
            values.append(data[field])
    
    if not updates:
        conn.close()
        return jsonify({'error': 'No valid fields to update'}), 400
    
    # Add updated_at timestamp
    updates.append("updated_at = ?")
    values.append(datetime.utcnow().isoformat() + 'Z')
    values.append(parent_id)
    
    query = f"UPDATE parents SET {', '.join(updates)} WHERE parent_id = ?"
    cursor.execute(query, values)
    conn.commit()
    
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': 'Parent not found'}), 404
    
    conn.close()
    return jsonify({'success': True, 'message': 'Parent updated successfully'})


@app.route('/api/students', methods=['POST'])
def create_student():
    """Create a new student"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    parent_id = data.get('parent_id')
    
    if not parent_id:
        conn.close()
        return jsonify({'error': 'parent_id is required'}), 400
    
    # Verify parent exists
    cursor.execute('SELECT parent_id FROM parents WHERE parent_id = ?', (parent_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Parent not found'}), 404
    
    from util import generate_uuid, get_current_timestamp
    student_id = generate_uuid()
    now = get_current_timestamp()
    
    cursor.execute('''
        INSERT INTO students (
            student_id, parent_id, first_name, last_name, age_text, age_years,
            program_interest, class_day, class_time, teacher_id, added_date, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        student_id,
        parent_id,
        data.get('first_name', ''),
        data.get('last_name'),
        data.get('age_text'),
        float(data.get('age_years')) if data.get('age_years') else None,
        data.get('program_interest'),
        data.get('class_day'),
        data.get('class_time'),
        data.get('teacher_id'),
        data.get('added_date'),  # Can be set manually, or will be updated from subscriptions
        now,
        now
    ))
    
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'student_id': student_id, 'message': 'Student created successfully'})


@app.route('/api/students/merge', methods=['POST'])
def merge_students():
    """Merge two students into one"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    keep_student_id = data.get('keep_student_id')
    merge_student_id = data.get('merge_student_id')
    
    if not keep_student_id or not merge_student_id:
        conn.close()
        return jsonify({'error': 'Both keep_student_id and merge_student_id are required'}), 400
    
    if keep_student_id == merge_student_id:
        conn.close()
        return jsonify({'error': 'Cannot merge a student with itself'}), 400
    
    # Verify both students exist
    cursor.execute('SELECT * FROM students WHERE student_id IN (?, ?)', (keep_student_id, merge_student_id))
    students = cursor.fetchall()
    if len(students) != 2:
        conn.close()
        return jsonify({'error': 'One or both students not found'}), 404
    
    # Verify they have the same parent
    student_dicts = [dict(s) for s in students]
    if student_dicts[0]['parent_id'] != student_dicts[1]['parent_id']:
        conn.close()
        return jsonify({'error': 'Students must have the same parent to merge'}), 400
    
    # Merge subscriptions from merge_student to keep_student
    # First, get all subscriptions from merge_student
    cursor.execute('SELECT * FROM subscriptions WHERE student_id = ?', (merge_student_id,))
    merge_subscriptions = cursor.fetchall()
    
    # Get existing subscriptions for keep_student to check for duplicates
    cursor.execute('SELECT service_code, subscription_key FROM subscriptions WHERE student_id = ?', (keep_student_id,))
    existing_subs = {row['service_code']: row['subscription_key'] for row in cursor.fetchall()}
    
    for sub in merge_subscriptions:
        sub_dict = dict(sub)
        service_code = sub_dict['service_code']
        new_subscription_key = f"{keep_student_id}::{service_code}"
        
        # Check if this service_code already exists for keep_student
        if service_code in existing_subs:
            # Duplicate service_code - we need to either:
            # 1. Merge the subscriptions (if they're the same)
            # 2. Update the service_code to make it unique
            # For now, let's update the subscription_key and keep both
            # But first check if subscription_key already exists
            cursor.execute('SELECT subscription_id FROM subscriptions WHERE subscription_key = ?', (new_subscription_key,))
            if cursor.fetchone():
                # Key already exists - append a suffix to make it unique
                new_subscription_key = f"{keep_student_id}::{service_code}_merged_{sub_dict['subscription_id'][:8]}"
        
        # Update the subscription
        cursor.execute('''
            UPDATE subscriptions
            SET student_id = ?,
                subscription_key = ?,
                updated_at = ?
            WHERE subscription_id = ?
        ''', (keep_student_id, new_subscription_key, datetime.utcnow().isoformat() + 'Z', sub_dict['subscription_id']))
        
        # Update schedule templates linked to this subscription
        cursor.execute('''
            UPDATE schedule_templates
            SET student_id = ?,
                updated_at = ?
            WHERE subscription_id = ?
        ''', (keep_student_id, datetime.utcnow().isoformat() + 'Z', sub_dict['subscription_id']))
    
    # Update schedule templates linked to merge_student (if subscription_id is NULL, link by student_id)
    cursor.execute('''
        UPDATE schedule_templates
        SET student_id = ?,
            updated_at = ?
        WHERE student_id = ?
          AND (subscription_id IS NULL OR subscription_id NOT IN (SELECT subscription_id FROM subscriptions WHERE student_id = ?))
    ''', (keep_student_id, datetime.utcnow().isoformat() + 'Z', merge_student_id, keep_student_id))
    
    # Update attendance records linked to merge_student
    cursor.execute('''
        UPDATE attendance
        SET student_id = ?,
            student_name_original = COALESCE(
                student_name_original,
                (SELECT first_name || COALESCE(' ' || NULLIF(last_name, ''), '') FROM students WHERE student_id = ?)
            ),
            updated_at = ?
        WHERE student_id = ?
    ''', (keep_student_id, keep_student_id, datetime.utcnow().isoformat() + 'Z', merge_student_id))
    
    # Merge student data - keep non-null values from merge_student if keep_student has null
    cursor.execute('''
        UPDATE students SET
            first_name = COALESCE(first_name, (SELECT first_name FROM students WHERE student_id = ?)),
            last_name = COALESCE(last_name, (SELECT last_name FROM students WHERE student_id = ?)),
            age_text = COALESCE(age_text, (SELECT age_text FROM students WHERE student_id = ?)),
            age_years = COALESCE(age_years, (SELECT age_years FROM students WHERE student_id = ?)),
            program_interest = COALESCE(program_interest, (SELECT program_interest FROM students WHERE student_id = ?)),
            class_day = COALESCE(class_day, (SELECT class_day FROM students WHERE student_id = ?)),
            class_time = COALESCE(class_time, (SELECT class_time FROM students WHERE student_id = ?)),
            teacher_id = COALESCE(teacher_id, (SELECT teacher_id FROM students WHERE student_id = ?)),
            updated_at = ?
        WHERE student_id = ?
    ''', (merge_student_id, merge_student_id, merge_student_id, merge_student_id, merge_student_id, 
          merge_student_id, merge_student_id, merge_student_id, datetime.utcnow().isoformat() + 'Z', keep_student_id))
    
    # Delete the merged student
    cursor.execute('DELETE FROM students WHERE student_id = ?', (merge_student_id,))
    
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Students merged successfully'})


@app.route('/api/students/<student_id>/split', methods=['POST'])
def split_student():
    """Split a student into two separate students"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    original_student_id = data.get('student_id')
    new_student_data = data.get('new_student')
    
    if not original_student_id or not new_student_data:
        conn.close()
        return jsonify({'error': 'student_id and new_student data are required'}), 400
    
    # Get original student
    cursor.execute('SELECT * FROM students WHERE student_id = ?', (original_student_id,))
    original = cursor.fetchone()
    if not original:
        conn.close()
        return jsonify({'error': 'Student not found'}), 404
    
    original = dict(original)
    
    # Create new student
    from util import generate_uuid, get_current_timestamp
    new_student_id = generate_uuid()
    now = get_current_timestamp()
    
    cursor.execute('''
        INSERT INTO students (
            student_id, parent_id, first_name, last_name, age_text, age_years,
            program_interest, class_day, class_time, teacher_id, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        new_student_id,
        original['parent_id'],
        new_student_data.get('first_name', ''),
        new_student_data.get('last_name'),
        new_student_data.get('age_text'),
        float(new_student_data.get('age_years')) if new_student_data.get('age_years') else None,
        new_student_data.get('program_interest'),
        new_student_data.get('class_day'),
        new_student_data.get('class_time'),
        new_student_data.get('teacher_id'),
        now,
        now
    ))
    
    # Move specified subscriptions to new student
    subscription_ids = data.get('subscription_ids', [])
    if subscription_ids:
        placeholders = ','.join(['?'] * len(subscription_ids))
        cursor.execute(f'''
            UPDATE subscriptions
            SET student_id = ?,
                subscription_key = REPLACE(subscription_key, ?, ?),
                updated_at = ?
            WHERE subscription_id IN ({placeholders})
        ''', (new_student_id, original_student_id, new_student_id, datetime.utcnow().isoformat() + 'Z') + tuple(subscription_ids))
        
        # Update schedule templates for moved subscriptions
        cursor.execute(f'''
            UPDATE schedule_templates
            SET student_id = ?,
                updated_at = ?
            WHERE subscription_id IN ({placeholders})
        ''', (new_student_id, datetime.utcnow().isoformat() + 'Z') + tuple(subscription_ids))
        
        # Update attendance records for moved subscriptions
        # Get the new student's name for attendance records
        cursor.execute('SELECT first_name, last_name FROM students WHERE student_id = ?', (new_student_id,))
        new_student = cursor.fetchone()
        new_student_name = f"{new_student['first_name'] or ''} {new_student.get('last_name', '') or ''}".strip() if new_student else ''
        
        # Update attendance records that match the moved subscriptions' schedules
        for sub_id in subscription_ids:
            # Get subscription details
            cursor.execute('SELECT class_day, class_time FROM subscriptions WHERE subscription_id = ?', (sub_id,))
            sub = cursor.fetchone()
            if sub:
                sub_dict = dict(sub)
                # Update attendance records that match this subscription's schedule
                cursor.execute('''
                    UPDATE attendance
                    SET student_id = ?,
                        student_name_original = COALESCE(student_name_original, ?),
                        updated_at = ?
                    WHERE student_id = ?
                      AND class_day = ?
                      AND class_time = ?
                ''', (new_student_id, new_student_name, datetime.utcnow().isoformat() + 'Z', 
                      original_student_id, sub_dict.get('class_day'), sub_dict.get('class_time')))
    
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'new_student_id': new_student_id, 'message': 'Student split successfully'})


@app.route('/api/students/<student_id>', methods=['DELETE'])
def delete_student(student_id):
    """Delete a student (and their subscriptions, schedule templates, and attendance)"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Check if student exists
    cursor.execute('SELECT student_id FROM students WHERE student_id = ?', (student_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Student not found'}), 404
    
    # Get student name before deleting
    cursor.execute('SELECT first_name, last_name FROM students WHERE student_id = ?', (student_id,))
    student = cursor.fetchone()
    student_name = f"{student['first_name'] or ''} {student.get('last_name', '') or ''}".strip() if student else ''
    
    # Get subscription IDs before deleting
    cursor.execute('SELECT subscription_id FROM subscriptions WHERE student_id = ?', (student_id,))
    subscription_ids = [row['subscription_id'] for row in cursor.fetchall()]
    
    # Delete schedule templates linked to this student's subscriptions
    if subscription_ids:
        placeholders = ','.join(['?'] * len(subscription_ids))
        cursor.execute(f'DELETE FROM schedule_templates WHERE subscription_id IN ({placeholders})', tuple(subscription_ids))
    
    # Delete schedule templates linked directly to student (if any)
    cursor.execute('DELETE FROM schedule_templates WHERE student_id = ?', (student_id,))
    
    # Unlink attendance records (set student_id to NULL to preserve history)
    cursor.execute('''
        UPDATE attendance
        SET student_id = NULL,
            student_name_original = COALESCE(
                student_name_original,
                ?
            ),
            updated_at = ?
        WHERE student_id = ?
    ''', (student_name, datetime.utcnow().isoformat() + 'Z', student_id))
    
    # Delete subscriptions first (foreign key constraint)
    cursor.execute('DELETE FROM subscriptions WHERE student_id = ?', (student_id,))
    
    # Delete student
    cursor.execute('DELETE FROM students WHERE student_id = ?', (student_id,))
    conn.commit()
    
    conn.close()
    return jsonify({'success': True, 'message': 'Student and associated data deleted successfully'})


@app.route('/api/student/<student_id>', methods=['PUT'])
def update_student(student_id):
    """Update student information"""
    conn = get_connection()
    cursor = conn.cursor()
    
    try:
        data = request.get_json()
        
        # Verify student exists first
        cursor.execute('SELECT student_id FROM students WHERE student_id = ?', (student_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'error': 'Student not found'}), 404
        
        # Build update query dynamically
        updates = []
        values = []
        
        allowed_fields = ['first_name', 'last_name', 'age_text', 'age_years', 'program_interest', 'class_day', 'class_time', 'teacher_id', 'added_date']
        
        for field in allowed_fields:
            if field in data:
                updates.append(f"{field} = ?")
                if field == 'age_years':
                    if data[field] is not None and data[field] != '':
                        try:
                            values.append(float(data[field]))
                        except (ValueError, TypeError):
                            values.append(None)
                    else:
                        values.append(None)
                elif field == 'teacher_id':
                    # Handle teacher_id: empty string or None becomes None
                    teacher_id = data[field]
                    if teacher_id == '' or teacher_id is None:
                        values.append(None)
                    else:
                        # Verify teacher exists if provided
                        cursor.execute('SELECT teacher_id FROM teachers WHERE teacher_id = ?', (teacher_id,))
                        if not cursor.fetchone():
                            conn.close()
                            return jsonify({'error': f'Teacher with ID {teacher_id} not found'}), 400
                        values.append(teacher_id)
                elif field == 'added_date':
                    # Handle added_date: preserve date format, empty string becomes None
                    value = data[field]
                    if value and value.strip():
                        # Ensure it's in YYYY-MM-DD format
                        if len(value) > 10:
                            value = value[:10]
                        values.append(value)
                    else:
                        values.append(None)
                else:
                    # For text fields, convert empty strings to None
                    value = data[field]
                    values.append(value if value and value != '' else None)
        
        if not updates:
            conn.close()
            return jsonify({'error': 'No valid fields to update'}), 400
        
        # Add updated_at timestamp
        updates.append("updated_at = ?")
        values.append(datetime.utcnow().isoformat() + 'Z')
        values.append(student_id)
        
        query = f"UPDATE students SET {', '.join(updates)} WHERE student_id = ?"
        cursor.execute(query, values)
        conn.commit()
        
        if cursor.rowcount == 0:
            conn.close()
            return jsonify({'error': 'Student not found'}), 404
        
        conn.close()
        return jsonify({'success': True, 'message': 'Student updated successfully'})
    
    except sqlite3.IntegrityError as e:
        conn.rollback()
        conn.close()
        error_msg = str(e)
        if 'FOREIGN KEY constraint failed' in error_msg:
            return jsonify({'error': 'Invalid teacher ID or foreign key constraint violation'}), 400
        return jsonify({'error': f'Database error: {error_msg}'}), 400
    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({'error': f'Error updating student: {str(e)}'}), 500


@app.route('/api/student/<student_id>/set-parent', methods=['PUT'])
def set_student_as_parent(student_id):
    """Set student as parent (student is also the parent)"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    new_parent_id = data.get('parent_id')
    is_parent = data.get('is_parent', False)
    
    if not new_parent_id:
        conn.close()
        return jsonify({'error': 'parent_id is required'}), 400
    
    # Verify student exists
    cursor.execute('SELECT * FROM students WHERE student_id = ?', (student_id,))
    student = cursor.fetchone()
    if not student:
        conn.close()
        return jsonify({'error': 'Student not found'}), 404
    
    # If setting as parent, new_parent_id should be the student_id itself
    # If unsetting, new_parent_id should be the original parent_id
    # Update the student's parent_id
    cursor.execute('''
        UPDATE students 
        SET parent_id = ?, updated_at = ?
        WHERE student_id = ?
    ''', (new_parent_id, datetime.utcnow().isoformat() + 'Z', student_id))
    
    conn.commit()
    
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': 'Failed to update student'}), 500
    
    conn.close()
    return jsonify({'success': True, 'message': 'Student relationship updated successfully'})


@app.route('/api/teachers', methods=['GET'])
def get_teachers():
    """Get all teachers"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('SELECT * FROM teachers ORDER BY name')
    teachers = [dict(row) for row in cursor.fetchall()]
    
    conn.close()
    return jsonify(teachers)


@app.route('/api/teachers', methods=['POST'])
def create_teacher():
    """Create a new teacher"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    name = data.get('name')
    
    if not name:
        conn.close()
        return jsonify({'error': 'Teacher name is required'}), 400
    
    # Check if teacher already exists
    cursor.execute('SELECT teacher_id FROM teachers WHERE name = ?', (name,))
    existing = cursor.fetchone()
    if existing:
        conn.close()
        return jsonify({'error': 'Teacher with this name already exists'}), 400
    
    # Create new teacher
    from util import generate_uuid, get_current_timestamp
    teacher_id = generate_uuid()
    now = get_current_timestamp()
    
    cursor.execute('''
        INSERT INTO teachers (teacher_id, name, email, phone, notes, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (
        teacher_id,
        name,
        data.get('email'),
        data.get('phone'),
        data.get('notes'),
        now,
        now
    ))
    
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'teacher_id': teacher_id, 'message': 'Teacher created successfully'})


@app.route('/api/teachers/<teacher_id>', methods=['PUT'])
def update_teacher(teacher_id):
    """Update teacher information"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    
    updates = []
    values = []
    
    allowed_fields = ['name', 'email', 'phone', 'notes']
    
    for field in allowed_fields:
        if field in data:
            updates.append(f"{field} = ?")
            values.append(data[field])
    
    if not updates:
        conn.close()
        return jsonify({'error': 'No valid fields to update'}), 400
    
    updates.append("updated_at = ?")
    values.append(datetime.utcnow().isoformat() + 'Z')
    values.append(teacher_id)
    
    query = f"UPDATE teachers SET {', '.join(updates)} WHERE teacher_id = ?"
    cursor.execute(query, values)
    conn.commit()
    
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': 'Teacher not found'}), 404
    
    conn.close()
    return jsonify({'success': True, 'message': 'Teacher updated successfully'})


@app.route('/api/teachers/<teacher_id>', methods=['DELETE'])
def delete_teacher(teacher_id):
    """Delete a teacher (only if no students are assigned)"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Check if any students are assigned to this teacher
    cursor.execute('SELECT COUNT(*) as count FROM students WHERE teacher_id = ?', (teacher_id,))
    result = cursor.fetchone()
    
    if result['count'] > 0:
        conn.close()
        return jsonify({'error': f'Cannot delete teacher: {result["count"]} student(s) are assigned'}), 400
    
    cursor.execute('DELETE FROM teachers WHERE teacher_id = ?', (teacher_id,))
    conn.commit()
    
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': 'Teacher not found'}), 404
    
    conn.close()
    return jsonify({'success': True, 'message': 'Teacher deleted successfully'})


@app.route('/api/subscriptions', methods=['POST'])
def create_subscription():
    """Create a new subscription"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    student_id = data.get('student_id')
    
    if not student_id:
        conn.close()
        return jsonify({'error': 'student_id is required'}), 400
    
    # Verify student exists
    cursor.execute('SELECT student_id FROM students WHERE student_id = ?', (student_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Student not found'}), 404
    
    from util import generate_uuid, get_current_timestamp
    subscription_id = generate_uuid()
    now = get_current_timestamp()
    
    # Build subscription_key
    service_code = data.get('service_code', '')
    subscription_key = f"{student_id}::{service_code}"
    
    # Check if subscription already exists
    cursor.execute('SELECT subscription_id FROM subscriptions WHERE subscription_key = ?', (subscription_key,))
    if cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Subscription with this service_code already exists for this student'}), 400
    
    cursor.execute('''
        INSERT INTO subscriptions (
            subscription_id, student_id, subscription_key, service_code, instrument,
            duration_min, is_trial, pipeline_stage, source_form_name, source_submission_date,
            source_intake_id, notes, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        subscription_id,
        student_id,
        subscription_key,
        service_code,
        data.get('instrument'),
        int(data.get('duration_min')) if data.get('duration_min') else None,
        1 if data.get('is_trial') else 0,
        data.get('pipeline_stage', 'lead'),
        data.get('source_form_name'),
        data.get('source_submission_date'),
        data.get('source_intake_id'),
        data.get('notes'),
        now,
        now
    ))
    
    # Update student's added_date if this subscription has an earlier source_submission_date
    if data.get('source_submission_date'):
        cursor.execute('''
            UPDATE students
            SET added_date = (
                SELECT MIN(source_submission_date)
                FROM subscriptions
                WHERE student_id = ?
                  AND source_submission_date IS NOT NULL
                  AND source_submission_date != ''
            )
            WHERE student_id = ?
              AND (added_date IS NULL 
                   OR added_date > ?
                   OR added_date = '')
        ''', (student_id, student_id, data.get('source_submission_date')))
    
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'subscription_id': subscription_id, 'message': 'Subscription created successfully'})


@app.route('/api/subscriptions/<subscription_id>', methods=['DELETE'])
def delete_subscription(subscription_id):
    """Delete a subscription"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Check if subscription exists
    cursor.execute('SELECT subscription_id FROM subscriptions WHERE subscription_id = ?', (subscription_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Subscription not found'}), 404
    
    cursor.execute('DELETE FROM subscriptions WHERE subscription_id = ?', (subscription_id,))
    conn.commit()
    
    conn.close()
    return jsonify({'success': True, 'message': 'Subscription deleted successfully'})


@app.route('/api/subscription/<subscription_id>', methods=['PUT'])
def update_subscription(subscription_id):
    """Update subscription information"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    
    # Build update query dynamically
    updates = []
    values = []
    
    allowed_fields = ['pipeline_stage', 'service_code', 'instrument', 'duration_min', 'notes', 'is_trial', 'class_day', 'class_time']
    
    for field in allowed_fields:
        if field in data:
            updates.append(f"{field} = ?")
            if field == 'duration_min' and data[field] is not None:
                values.append(int(data[field]))
            elif field == 'is_trial':
                values.append(1 if data[field] else 0)
            elif field in ['class_day', 'class_time']:
                # Handle empty strings for schedule fields
                value = data[field]
                values.append(value if value and value.strip() else None)
            else:
                values.append(data[field] if data[field] is not None else None)
    
    if not updates:
        conn.close()
        return jsonify({'error': 'No valid fields to update'}), 400
    
    # If service_code is updated, also update subscription_key
    if 'service_code' in data:
        # Get student_id first
        cursor.execute('SELECT student_id FROM subscriptions WHERE subscription_id = ?', (subscription_id,))
        student_row = cursor.fetchone()
        if student_row:
            student_id = student_row['student_id']
            new_service_code = data.get('service_code', '')
            new_subscription_key = f"{student_id}::{new_service_code}"
            updates.append("subscription_key = ?")
            values.append(new_subscription_key)
    
    # Add updated_at timestamp
    updates.append("updated_at = ?")
    values.append(datetime.utcnow().isoformat() + 'Z')
    values.append(subscription_id)
    
    query = f"UPDATE subscriptions SET {', '.join(updates)} WHERE subscription_id = ?"
    cursor.execute(query, values)
    conn.commit()
    
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': 'Subscription not found'}), 404
    
    conn.close()
    return jsonify({'success': True, 'message': 'Subscription updated successfully'})


@app.route('/api/generate-message', methods=['POST'])
def generate_message():
    """Generate personalized message using OpenAI"""
    if not OPENAI_AVAILABLE:
        return jsonify({'error': 'OpenAI package not installed. Run: pip install openai'}), 500
    
    data = request.get_json()
    template = data.get('template', '')
    context = data.get('context', {})  # Contains parent_name, student_name, teacher_name, etc.
    conversation_history = data.get('conversation_history', [])
    
    api_key = config.OPENAI_API_KEY or os.environ.get('OPENAI_API_KEY')
    if not api_key:
        return jsonify({'error': 'OpenAI API key not configured. Set OPENAI_API_KEY environment variable.'}), 400
    
    openai.api_key = api_key
    
    try:
        # Build system prompt
        system_prompt = """You are a helpful assistant that personalizes messages for a music school. 
You will receive a message template with placeholders like {parent_name}, {student_name}, {teacher_name}, etc.
Replace these placeholders with the actual values provided and return a personalized message.
Keep the tone conversational and friendly - this is a close-knit community. 
Do not add any signatures, sign-offs, or formal closings at the end - keep it conversational.
Keep the same tone as the template."""
        
        # Replace placeholders in template
        personalized_template = template.format(**context)
        
        # Build user message
        user_message = f"""Please personalize this message template:

Template: {personalized_template}

Context provided:
- Parent Name: {context.get('parent_name', 'N/A')}
- Student Name: {context.get('student_name', 'N/A')}
- Teacher Name: {context.get('teacher_name', 'N/A')}
- Additional Info: {context.get('additional_info', 'None')}

Please return the personalized message ready to send. Keep it conversational and friendly - no signatures or formal closings needed."""
        
        # Add conversation history if provided
        messages = [{"role": "system", "content": system_prompt}]
        for msg in conversation_history:
            messages.append(msg)
        messages.append({"role": "user", "content": user_message})
        
        # Call OpenAI API (supports both old and new API structure)
        try:
            # Try new API structure first (OpenAI 1.0+)
            if hasattr(openai, 'OpenAI'):
                client = openai.OpenAI(api_key=api_key)
                response = client.chat.completions.create(
                    model="gpt-3.5-turbo",
                    messages=messages,
                    temperature=0.7,
                    max_tokens=500
                )
                generated_message = response.choices[0].message.content
            else:
                # Fall back to old API structure (openai < 1.0)
                openai.api_key = api_key
                response = openai.ChatCompletion.create(
                    model="gpt-3.5-turbo",
                    messages=messages,
                    temperature=0.7,
                    max_tokens=500
                )
                generated_message = response.choices[0].message.content
        except Exception as api_error:
            return jsonify({'error': f'OpenAI API error: {str(api_error)}'}), 500
        
        return jsonify({
            'success': True,
            'message': generated_message,
            'usage': response.usage.to_dict() if hasattr(response.usage, 'to_dict') else {}
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/get-client-details', methods=['POST'])
def get_client_details():
    """Get client and student details for message personalization"""
    data = request.get_json()
    parent_ids = data.get('parent_ids', [])
    
    conn = get_connection()
    cursor = conn.cursor()
    
    clients = []
    for parent_id in parent_ids:
        # Get parent info
        cursor.execute('SELECT first_name, last_name, primary_email, primary_phone_e164 FROM parents WHERE parent_id = ?', (parent_id,))
        parent = cursor.fetchone()
        if parent:
            # Ensure phone and email are returned as strings or None (not empty strings)
            phone = parent[3] if parent[3] else None
            email = parent[2] if parent[2] else None
            parent_dict = {
                'parent_id': parent_id,
                'parent_name': f"{parent[0] or ''} {parent[1] or ''}".strip(),
                'email': email,
                'phone': phone,
                'students': []
            }
            
            # Get students for this parent
            cursor.execute('SELECT student_id, first_name, last_name FROM students WHERE parent_id = ?', (parent_id,))
            students = cursor.fetchall()
            for student in students:
                parent_dict['students'].append({
                    'student_id': student[0],
                    'student_name': f"{student[1] or ''} {student[2] or ''}".strip()
                })
            
            clients.append(parent_dict)
    
    conn.close()
    return jsonify({'success': True, 'clients': clients})




@app.route('/attendance')
def attendance():
    """Attendance management page"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Get filter parameters
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')
    student_id = request.args.get('student_id', '')
    teacher_id = request.args.get('teacher_id', '')
    attended_filter = request.args.get('attended', '')
    
    # Get filter for unlinked records
    unlinked_only = request.args.get('unlinked_only', '')
    
    # Build query
    query = '''
        SELECT a.*, 
               s.first_name as student_first_name, s.last_name as student_last_name,
               t.name as teacher_name,
               CASE WHEN a.student_id IS NULL THEN 1 ELSE 0 END as is_unlinked,
               COALESCE(
                   s.first_name || COALESCE(' ' || NULLIF(s.last_name, ''), ''),
                   a.student_name_original,
                   'Unknown'
               ) as display_student_name,
               COALESCE(a.attendance_status, 
                   CASE WHEN a.attended = 1 THEN 'yes' ELSE 'no' END,
                   'TBD') as attendance_status
        FROM attendance a
        LEFT JOIN students s ON a.student_id = s.student_id
        LEFT JOIN teachers t ON a.teacher_id = t.teacher_id
        WHERE 1=1
    '''
    params = []
    
    if date_from:
        query += ' AND a.class_date >= ?'
        params.append(date_from)
    
    if date_to:
        query += ' AND a.class_date <= ?'
        params.append(date_to)
    
    if student_id:
        query += ' AND a.student_id = ?'
        params.append(student_id)
    
    if teacher_id:
        query += ' AND a.teacher_id = ?'
        params.append(teacher_id)
    
    if attended_filter != '':
        query += ' AND a.attended = ?'
        params.append(1 if attended_filter == 'yes' else 0)
    
    if unlinked_only == 'yes':
        query += ' AND a.student_id IS NULL'
    
    query += ' ORDER BY a.class_date DESC, a.class_time DESC LIMIT 500'
    
    cursor.execute(query, params)
    attendance_records = []
    for row in cursor.fetchall():
        record = dict(row)
        # Format time consistently
        if 'class_time' in record:
            record['class_time'] = format_time(record.get('class_time'))
        attendance_records.append(record)
    
    # Get all students for filter dropdown
    cursor.execute('SELECT student_id, first_name, last_name FROM students ORDER BY first_name')
    students = [dict(row) for row in cursor.fetchall()]
    
    # Get all teachers for filter dropdown
    cursor.execute('SELECT teacher_id, name FROM teachers ORDER BY name')
    teachers = [dict(row) for row in cursor.fetchall()]
    
    # Count unlinked records (before closing connection)
    cursor.execute('SELECT COUNT(*) as count FROM attendance WHERE student_id IS NULL')
    unlinked_count = cursor.fetchone()['count']
    
    conn.close()
    
    return render_template('attendance.html', 
                         attendance=attendance_records,
                         students=students,
                         teachers=teachers,
                         unlinked_count=unlinked_count,
                         filters={
                             'date_from': date_from,
                             'date_to': date_to,
                             'student_id': student_id,
                             'teacher_id': teacher_id,
                             'attended': attended_filter,
                             'unlinked_only': unlinked_only
                         })


@app.route('/api/attendance', methods=['POST'])
def create_attendance():
    """Create a new attendance record"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    student_id = data.get('student_id')
    class_date = data.get('class_date')
    
    if not student_id or not class_date:
        conn.close()
        return jsonify({'error': 'student_id and class_date are required'}), 400
    
    # Check if record already exists
    cursor.execute('''
        SELECT attendance_id FROM attendance
        WHERE student_id = ? AND class_date = ? AND class_time = ?
    ''', (student_id, class_date, data.get('class_time')))
    
    if cursor.fetchone():
        conn.close()
        return jsonify({'error': 'Attendance record already exists for this date/time'}), 400
    
    from util import generate_uuid, get_current_timestamp
    attendance_id = generate_uuid()
    now = get_current_timestamp()
    
    cursor.execute('''
        INSERT INTO attendance (
            attendance_id, student_id, class_date, class_time, class_name,
            teacher_id, attended, skipped_reason, gave_24h_notice,
            credit, pay_teacher, day_of_student, week, notes,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        attendance_id,
        student_id,
        class_date,
        data.get('class_time'),
        data.get('class_name'),
        data.get('teacher_id'),
        1 if data.get('attended') else 0,
        data.get('skipped_reason'),
        1 if data.get('gave_24h_notice') else 0,
        1 if data.get('credit') else 0,
        1 if data.get('pay_teacher') else 0,
        data.get('day_of_student'),
        data.get('week'),
        data.get('notes'),
        now,
        now
    ))
    
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'attendance_id': attendance_id, 'message': 'Attendance record created successfully'})


@app.route('/api/attendance/<attendance_id>', methods=['PUT'])
def update_attendance(attendance_id):
    """Update an attendance record"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    updates = []
    values = []
    
    allowed_fields = ['class_date', 'class_time', 'class_name', 'teacher_id', 
                     'attended', 'skipped_reason', 'gave_24h_notice', 
                     'credit', 'pay_teacher', 'day_of_student', 'week', 'notes']
    
    for field in allowed_fields:
        if field in data:
            if field in ['attended', 'gave_24h_notice', 'credit', 'pay_teacher']:
                updates.append(f"{field} = ?")
                values.append(1 if data[field] else 0)
            else:
                updates.append(f"{field} = ?")
                values.append(data[field] if data[field] is not None else None)
    
    if not updates:
        conn.close()
        return jsonify({'error': 'No valid fields to update'}), 400
    
    updates.append("updated_at = ?")
    values.append(datetime.utcnow().isoformat() + 'Z')
    values.append(attendance_id)
    
    query = f"UPDATE attendance SET {', '.join(updates)} WHERE attendance_id = ?"
    cursor.execute(query, values)
    conn.commit()
    
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': 'Attendance record not found'}), 404
    
    conn.close()
    return jsonify({'success': True, 'message': 'Attendance record updated successfully'})


@app.route('/api/attendance/<attendance_id>', methods=['GET'])
def get_attendance(attendance_id):
    """Get a single attendance record"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT * FROM attendance WHERE attendance_id = ?
    ''', (attendance_id,))
    
    record = cursor.fetchone()
    conn.close()
    
    if not record:
        return jsonify({'error': 'Attendance record not found'}), 404
    
    record_dict = dict(record)
    # Format time consistently
    if 'class_time' in record_dict:
        record_dict['class_time'] = format_time(record_dict.get('class_time'))
    
    return jsonify({'success': True, 'record': record_dict})


@app.route('/api/attendance/<attendance_id>', methods=['DELETE'])
def delete_attendance(attendance_id):
    """Delete an attendance record"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('DELETE FROM attendance WHERE attendance_id = ?', (attendance_id,))
    conn.commit()
    
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': 'Attendance record not found'}), 404
    
    conn.close()
    return jsonify({'success': True, 'message': 'Attendance record deleted successfully'})


@app.route('/scheduling')
def scheduling():
    """Scheduling automation page"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Get all schedule templates - one per active subscription
    cursor.execute('''
        SELECT st.*, 
               s.first_name as student_first_name, s.last_name as student_last_name,
               t.name as teacher_name,
               sub.service_code,
               sub.pipeline_stage,
               CASE WHEN sub.pipeline_stage = 'active' AND sub.is_trial = 0 THEN 1 ELSE 0 END as is_student_active
        FROM schedule_templates st
        LEFT JOIN students s ON st.student_id = s.student_id
        LEFT JOIN teachers t ON st.teacher_id = t.teacher_id
        LEFT JOIN subscriptions sub ON st.subscription_id = sub.subscription_id
        WHERE sub.pipeline_stage = 'active'
          AND sub.is_trial = 0
        ORDER BY s.first_name, sub.service_code, st.class_day, st.class_time
    ''')
    templates = []
    for row in cursor.fetchall():
        template = dict(row)
        # Format time consistently
        if 'class_time' in template:
            template['class_time'] = format_time(template.get('class_time'))
        templates.append(template)
    
    # Get all days off
    cursor.execute('SELECT * FROM days_off ORDER BY date')
    days_off = [dict(row) for row in cursor.fetchall()]
    
    # Get all active students for dropdown (students with active subscriptions)
    cursor.execute('''
        SELECT DISTINCT s.student_id, s.first_name, s.last_name,
               CASE WHEN EXISTS (
                   SELECT 1 FROM subscriptions sub
                   WHERE sub.student_id = s.student_id
                   AND sub.pipeline_stage = 'active'
                   AND sub.is_trial = 0
               ) THEN 1 ELSE 0 END as is_active
        FROM students s
        WHERE EXISTS (
            SELECT 1 FROM subscriptions sub
            WHERE sub.student_id = s.student_id
            AND sub.pipeline_stage = 'active'
            AND sub.is_trial = 0
        )
        ORDER BY s.first_name
    ''')
    students = [dict(row) for row in cursor.fetchall()]
    
    # Get all teachers for dropdown
    cursor.execute('SELECT teacher_id, name FROM teachers ORDER BY name')
    teachers = [dict(row) for row in cursor.fetchall()]
    
    # Get statistics (only active students)
    cursor.execute('''
        SELECT COUNT(*) as count 
        FROM schedule_templates st
        JOIN students s ON st.student_id = s.student_id
        WHERE st.is_active = 1
        AND EXISTS (
            SELECT 1 FROM subscriptions sub
            WHERE sub.student_id = s.student_id
            AND sub.pipeline_stage = 'active'
            AND sub.is_trial = 0
        )
    ''')
    active_templates = cursor.fetchone()['count']
    
    cursor.execute('SELECT COUNT(*) as count FROM days_off WHERE date >= date("now")')
    upcoming_days_off = cursor.fetchone()['count']
    
    conn.close()
    return render_template('scheduling.html',
                         templates=templates,
                         days_off=days_off,
                         students=students,
                         teachers=teachers,
                         stats={
                             'active_templates': active_templates,
                             'upcoming_days_off': upcoming_days_off
                         })


@app.route('/api/schedule-templates', methods=['POST'])
def create_schedule_template():
    """Create a new schedule template"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    student_id = data.get('student_id')
    class_day = data.get('class_day')
    class_time = data.get('class_time')
    
    if not student_id or not class_day or not class_time:
        conn.close()
        return jsonify({'error': 'student_id, class_day, and class_time are required'}), 400
    
    from util import generate_uuid, get_current_timestamp
    template_id = generate_uuid()
    now = get_current_timestamp()
    
    cursor.execute('''
        INSERT INTO schedule_templates (
            template_id, student_id, class_day, class_time, class_name,
            teacher_id, duration_min, is_active, start_date, end_date, notes,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        template_id,
        student_id,
        class_day,
        class_time,
        data.get('class_name'),
        data.get('teacher_id'),
        int(data.get('duration_min', 60)),
        1 if data.get('is_active', True) else 0,
        data.get('start_date'),
        data.get('end_date'),
        data.get('notes'),
        now,
        now
    ))
    
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'template_id': template_id, 'message': 'Schedule template created successfully'})


@app.route('/api/schedule-templates/<template_id>', methods=['GET'])
def get_schedule_template(template_id):
    """Get a single schedule template"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('SELECT * FROM schedule_templates WHERE template_id = ?', (template_id,))
    template = cursor.fetchone()
    conn.close()
    
    if not template:
        return jsonify({'error': 'Schedule template not found'}), 404
    
    template_dict = dict(template)
    # Format time consistently
    if 'class_time' in template_dict:
        template_dict['class_time'] = format_time(template_dict.get('class_time'))
    
    return jsonify({'success': True, 'template': template_dict})


@app.route('/api/schedule-templates/<template_id>', methods=['PUT'])
def update_schedule_template(template_id):
    """Update a schedule template"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    updates = []
    values = []
    
    allowed_fields = ['student_id', 'class_day', 'class_time', 'class_name', 'teacher_id',
                     'duration_min', 'is_active', 'start_date', 'end_date', 'notes']
    
    for field in allowed_fields:
        if field in data:
            updates.append(f"{field} = ?")
            if field in ['duration_min']:
                values.append(int(data[field]) if data[field] is not None else None)
            elif field == 'is_active':
                values.append(1 if data[field] else 0)
            else:
                values.append(data[field] if data[field] is not None else None)
    
    if not updates:
        conn.close()
        return jsonify({'error': 'No valid fields to update'}), 400
    
    updates.append("updated_at = ?")
    values.append(datetime.utcnow().isoformat() + 'Z')
    values.append(template_id)
    
    query = f"UPDATE schedule_templates SET {', '.join(updates)} WHERE template_id = ?"
    cursor.execute(query, values)
    conn.commit()
    
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': 'Schedule template not found'}), 404
    
    conn.close()
    return jsonify({'success': True, 'message': 'Schedule template updated successfully'})


@app.route('/api/schedule-templates/<template_id>', methods=['DELETE'])
def delete_schedule_template(template_id):
    """Delete a schedule template"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('DELETE FROM schedule_templates WHERE template_id = ?', (template_id,))
    conn.commit()
    
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': 'Schedule template not found'}), 404
    
    conn.close()
    return jsonify({'success': True, 'message': 'Schedule template deleted successfully'})


@app.route('/api/days-off', methods=['POST'])
def create_day_off():
    """Create a day off (holiday/closure)"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    date = data.get('date')
    
    if not date:
        conn.close()
        return jsonify({'error': 'date is required'}), 400
    
    from util import generate_uuid, get_current_timestamp
    day_off_id = generate_uuid()
    now = get_current_timestamp()
    
    try:
        cursor.execute('''
            INSERT INTO days_off (
                day_off_id, date, reason, is_recurring, recurring_pattern,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            day_off_id,
            date,
            data.get('reason'),
            1 if data.get('is_recurring', False) else 0,
            data.get('recurring_pattern'),
            now,
            now
        ))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'day_off_id': day_off_id, 'message': 'Day off created successfully'})
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({'error': 'Day off already exists for this date'}), 400


@app.route('/api/days-off/<day_off_id>', methods=['DELETE'])
def delete_day_off(day_off_id):
    """Delete a day off"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('DELETE FROM days_off WHERE day_off_id = ?', (day_off_id,))
    conn.commit()
    
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': 'Day off not found'}), 404
    
    conn.close()
    return jsonify({'success': True, 'message': 'Day off deleted successfully'})


@app.route('/api/automate/generate-attendance', methods=['POST'])
def api_generate_attendance():
    """Generate attendance records from templates"""
    from automate_scheduling import generate_attendance_for_date_range
    
    data = request.get_json()
    start_date = data.get('start_date', datetime.now().date().isoformat())
    end_date = data.get('end_date', (datetime.now() + timedelta(days=30)).date().isoformat())
    process_past = data.get('process_past', False)
    
    result = generate_attendance_for_date_range(start_date, end_date, process_past)
    return jsonify({'success': True, **result})


@app.route('/api/automate/mark-past-attended', methods=['POST'])
def api_mark_past_attended():
    """Mark past attendance records as attended"""
    from automate_scheduling import mark_past_dates_as_attended
    
    data = request.get_json()
    student_id = data.get('student_id')
    date_cutoff = data.get('date_cutoff')
    
    count = mark_past_dates_as_attended(student_id, date_cutoff)
    return jsonify({'success': True, 'updated_count': count})


@app.route('/attendance/weekly-review')
def weekly_attendance_review():
    """Weekly attendance review page"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Get week parameter (Monday date in YYYY-MM-DD format)
    week_monday = request.args.get('week', '')
    
    if not week_monday:
        # Default to current week's Monday
        from datetime import datetime, timedelta
        today = datetime.now()
        days_since_monday = today.weekday()  # 0 = Monday, 6 = Sunday
        monday = today - timedelta(days=days_since_monday)
        week_monday = monday.strftime('%Y-%m-%d')
    
    # Calculate Sunday of the week
    from datetime import datetime, timedelta
    monday_date = datetime.strptime(week_monday, '%Y-%m-%d')
    sunday_date = monday_date + timedelta(days=6)
    week_sunday = sunday_date.strftime('%Y-%m-%d')
    
    # Get all attendance records for this week
    # Match subscriptions by student, day of week, and time
    # Priority: Use attended field first (it's the source of truth), then attendance_status
    cursor.execute('''
        SELECT a.*,
               s.first_name as student_first_name, s.last_name as student_last_name,
               t.name as teacher_name,
               sub.service_code,
               CASE 
                   -- First check the attended field (source of truth)
                   WHEN a.attended = 1 THEN 'yes'
                   WHEN a.attended = 0 THEN 'no'
                   -- If attended is NULL, check attendance_status
                   WHEN a.attendance_status IN ('yes', 'no') THEN a.attendance_status
                   -- Only show TBD if both are unset
                   ELSE 'TBD'
               END as attendance_status,
               COALESCE(
                   s.first_name || COALESCE(' ' || NULLIF(s.last_name, ''), ''),
                   a.student_name_original,
                   'Unknown'
               ) as display_student_name
        FROM attendance a
        LEFT JOIN students s ON a.student_id = s.student_id
        LEFT JOIN teachers t ON a.teacher_id = t.teacher_id
        LEFT JOIN subscriptions sub ON a.student_id = sub.student_id 
            AND a.class_time = sub.class_time
            AND (
                (sub.pipeline_stage = 'active' AND sub.class_day IS NOT NULL
                 AND CASE 
                     WHEN strftime('%w', a.class_date) = '1' THEN sub.class_day = 'Monday'
                     WHEN strftime('%w', a.class_date) = '2' THEN sub.class_day = 'Tuesday'
                     WHEN strftime('%w', a.class_date) = '3' THEN sub.class_day = 'Wednesday'
                     WHEN strftime('%w', a.class_date) = '4' THEN sub.class_day = 'Thursday'
                     WHEN strftime('%w', a.class_date) = '5' THEN sub.class_day = 'Friday'
                     WHEN strftime('%w', a.class_date) = '6' THEN sub.class_day = 'Saturday'
                     WHEN strftime('%w', a.class_date) = '0' THEN sub.class_day = 'Sunday'
                 END)
                OR (sub.class_day IS NULL AND sub.class_time = a.class_time)
            )
        WHERE a.class_date >= ? AND a.class_date <= ?
        ORDER BY a.class_date ASC, a.class_time ASC
    ''', (week_monday, week_sunday))
    
    attendance_records = []
    for row in cursor.fetchall():
        record = dict(row)
        # Format time consistently
        if 'class_time' in record:
            record['class_time'] = format_time(record.get('class_time'))
        # Ensure boolean/integer fields are properly typed for JavaScript
        if 'gave_24h_notice' in record:
            record['gave_24h_notice'] = 1 if record['gave_24h_notice'] else 0
        if 'credit' in record:
            record['credit'] = 1 if record['credit'] else 0
        if 'pay_teacher' in record:
            record['pay_teacher'] = 1 if record['pay_teacher'] else 0
        attendance_records.append(record)
    
    # Get statistics
    total = len(attendance_records)
    yes_count = sum(1 for r in attendance_records if r.get('attendance_status') == 'yes')
    no_count = sum(1 for r in attendance_records if r.get('attendance_status') == 'no')
    tbd_count = sum(1 for r in attendance_records if r.get('attendance_status') == 'TBD' or not r.get('attendance_status'))
    
    conn.close()
    
    return render_template('weekly_attendance_review.html',
                         attendance_records=attendance_records,
                         week_monday=week_monday,
                         week_sunday=week_sunday,
                         stats={
                             'total': total,
                             'yes': yes_count,
                             'no': no_count,
                             'tbd': tbd_count
                         })


@app.route('/api/attendance/weekly-generate', methods=['POST'])
def generate_weekly_attendance():
    """Generate attendance records for a specific week"""
    try:
        from automate_scheduling import generate_attendance_for_date_range
        
        data = request.get_json() or {}
        week_monday = data.get('week_monday')  # Monday date in YYYY-MM-DD
        auto_create_templates = data.get('auto_create_templates', False)  # Option to auto-create templates
        
        if not week_monday:
            return jsonify({'success': False, 'error': 'week_monday is required', 'created': 0, 'skipped': 0}), 400
        
        # Calculate Sunday
        from datetime import datetime, timedelta
        try:
            monday_date = datetime.strptime(week_monday, '%Y-%m-%d')
        except ValueError:
            return jsonify({'success': False, 'error': 'Invalid date format. Use YYYY-MM-DD', 'created': 0, 'skipped': 0}), 400
        
        sunday_date = monday_date + timedelta(days=6)
        week_sunday = sunday_date.strftime('%Y-%m-%d')
        
        # Check if schedule templates exist
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT COUNT(*) as count FROM schedule_templates WHERE is_active = 1')
        template_count = cursor.fetchone()['count']
        conn.close()
        
        # If no templates exist and auto_create is enabled, create them
        if template_count == 0 and auto_create_templates:
            try:
                from automate_scheduling import create_schedule_templates_from_students
                create_result = create_schedule_templates_from_students()
                template_count = create_result.get('created', 0)
                if template_count == 0:
                    return jsonify({
                        'success': False,
                        'error': 'No schedule templates found and could not create any. Please ensure students have active subscriptions with class_day and class_time set, or create schedule templates manually.',
                        'created': 0,
                        'skipped': 0,
                        'hint': 'Go to /scheduling to create schedule templates manually'
                    })
            except ImportError as e:
                return jsonify({
                    'success': False,
                    'error': f'Function not available: {str(e)}',
                    'created': 0,
                    'skipped': 0
                }), 500
            except Exception as e:
                return jsonify({
                    'success': False,
                    'error': f'Error creating templates: {str(e)}',
                    'created': 0,
                    'skipped': 0
                }), 500
        
        if template_count == 0:
            return jsonify({
                'success': False,
                'error': 'No schedule templates found. Please create schedule templates first from the Scheduling page, or set class_day and class_time for students.',
                'created': 0,
                'skipped': 0,
                'hint': 'Go to /scheduling to create schedule templates'
            })
        
        try:
            # Allow processing past dates for weekly review (user wants to review past weeks)
            result = generate_attendance_for_date_range(week_monday, week_sunday, process_past=True)
        except Exception as e:
            return jsonify({
                'success': False,
                'error': f'Error generating attendance: {str(e)}',
                'created': 0,
                'skipped': 0
            }), 500
        
        # Add helpful message if no records were created
        if result.get('created', 0) == 0 and result.get('skipped', 0) == 0:
            debug_msg = result.get('debug_info', '')
            result['message'] = f'No attendance records were generated.\n\nDebug info: {debug_msg}\n\nPossible reasons:\n' \
                              '1. No schedule templates match the selected week\n' \
                              '2. All dates in the week are marked as days off\n' \
                              '3. The week is in the past and process_past is False\n' \
                              '4. Template days don\'t match the days in the selected week'
        
        return jsonify({'success': True, **result})
    
    except Exception as e:
        # Catch any unexpected errors and return JSON
        import traceback
        error_trace = traceback.format_exc()
        print(f"Error in generate_weekly_attendance: {error_trace}")
        return jsonify({
            'success': False,
            'error': f'Unexpected error: {str(e)}',
            'created': 0,
            'skipped': 0
        }), 500


@app.route('/api/attendance/<attendance_id>/status', methods=['PUT'])
def update_attendance_status(attendance_id):
    """Update attendance status (yes/no/TBD) and optional details for 'no'"""
    conn = get_connection()
    cursor = conn.cursor()
    
    data = request.get_json()
    status = data.get('status')  # 'yes', 'no', or 'TBD'
    
    if status not in ['yes', 'no', 'TBD']:
        conn.close()
        return jsonify({'error': 'Status must be yes, no, or TBD'}), 400
    
    # Build update query with optional fields for 'no' status
    updates = ['attendance_status = ?', 'attended = ?', 'updated_at = ?']
    values = [status, 1 if status == 'yes' else 0, datetime.utcnow().isoformat() + 'Z']
    
    # If status is 'no', include additional fields
    if status == 'no':
        if 'skipped_reason' in data:
            updates.append('skipped_reason = ?')
            values.append(data.get('skipped_reason') or None)
        
        if 'gave_24h_notice' in data:
            updates.append('gave_24h_notice = ?')
            values.append(1 if data.get('gave_24h_notice') else 0)
        
        if 'credit' in data:
            updates.append('credit = ?')
            values.append(1 if data.get('credit') else 0)
        
        if 'pay_teacher' in data:
            updates.append('pay_teacher = ?')
            values.append(1 if data.get('pay_teacher') else 0)
        
        if 'notes' in data:
            updates.append('notes = ?')
            values.append(data.get('notes') or None)
    
    values.append(attendance_id)
    
    query = f'UPDATE attendance SET {", ".join(updates)} WHERE attendance_id = ?'
    cursor.execute(query, values)
    
    conn.commit()
    
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': 'Attendance record not found'}), 404
    
    conn.close()
    return jsonify({'success': True, 'message': 'Attendance status updated successfully'})


if __name__ == '__main__':
    # Initialize database if needed
    init_database()
    
    # Set OpenAI API key from environment
    if not config.OPENAI_API_KEY and os.environ.get('OPENAI_API_KEY'):
        config.OPENAI_API_KEY = os.environ.get('OPENAI_API_KEY')
        openai.api_key = config.OPENAI_API_KEY
    
    print("=" * 60)
    print("Starting web server...")
    if config.OPENAI_API_KEY:
        print("✓ OpenAI API configured")
    else:
        print("⚠ OpenAI API key not configured (set OPENAI_API_KEY environment variable)")
    print("=" * 60)
    
    # Try ports 5000, 5001, or 5002 (5000 often taken by macOS AirPlay)
    import socket
    port = 5001  # Default to 5001 since 5000 is often taken by AirPlay
    for p in [5001, 5000, 5002]:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(('127.0.0.1', p))
            sock.close()
            port = p
            break
        except OSError:
            sock.close()
            continue
    
    print("Open one of these URLs in your browser:")
    print(f"  http://127.0.0.1:{port}")
    print(f"  http://localhost:{port}")
    print("=" * 60)
    
    try:
        app.run(debug=True, host='0.0.0.0', port=port, threaded=True)
    except OSError as e:
        if "Address already in use" in str(e):
            # Try fallback port
            fallback_port = 5002 if port != 5002 else 5003
            print(f"\nPort {port} is in use, trying port {fallback_port}...")
            app.run(debug=True, host='0.0.0.0', port=fallback_port, threaded=True)
        else:
            raise

