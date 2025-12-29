"""
Main processing function using SQLite for processing (reads from Google Sheets)
"""

from sheets_api import SheetsClient
from sheet import get_column_index, row_to_object
from intake_db import upsert_parent
from students_db import upsert_student
from students import parse_students_from_raw_row
from util import generate_uuid, get_current_timestamp
from database import get_connection, init_database
from main import (
    extract_instrument_from_form_name,
    parse_instruments_from_program,
    is_trial_form
)
import config
import time
from googleapiclient.errors import HttpError


def upsert_subscription(subscription_data):
    """
    Create or update subscription using subscription_key for deduplication
    
    Args:
        subscription_data: Dictionary with subscription data
    
    Returns:
        subscription_id string
    """
    subscription_key = subscription_data.get('subscriptionKey', '')
    if not subscription_key:
        return None
    
    conn = get_connection()
    cursor = conn.cursor()
    now = get_current_timestamp()
    
    # Check if subscription exists
    cursor.execute('''
        SELECT * FROM subscriptions WHERE subscription_key = ?
    ''', (subscription_key,))
    existing = cursor.fetchone()
    
    if existing:
        # Subscription exists - update if needed (migration scenario)
        existing_dict = dict(existing)
        subscription_id = existing_dict['subscription_id']
        
        # Check if needs migration (has old data in wrong columns)
        existing_service_code = str(existing_dict.get('service_code', '')).strip()
        needs_migration = (
            not existing_service_code or
            existing_service_code in ['lead', 'trial_booked'] or
            subscription_key not in [existing_dict.get('subscription_key', '')]
        )
        
        if needs_migration:
            cursor.execute('''
                UPDATE subscriptions SET
                    service_code = ?,
                    instrument = ?,
                    duration_min = ?,
                    is_trial = ?,
                    pipeline_stage = ?,
                    updated_at = ?
                WHERE subscription_id = ?
            ''', (
                subscription_data.get('serviceCode', ''),
                subscription_data.get('instrument', ''),
                subscription_data.get('durationMin'),
                1 if subscription_data.get('isTrial', False) else 0,
                subscription_data.get('pipelineStage', 'lead'),
                now,
                subscription_id
            ))
    else:
        # Create new subscription
        subscription_id = generate_uuid()
        cursor.execute('''
            INSERT INTO subscriptions (
                subscription_id, student_id, subscription_key, service_code, instrument,
                duration_min, is_trial, pipeline_stage, source_form_name,
                source_submission_date, source_intake_id, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            subscription_id,
            subscription_data.get('studentId', ''),
            subscription_key,
            subscription_data.get('serviceCode', ''),
            subscription_data.get('instrument', ''),
            subscription_data.get('durationMin'),
            1 if subscription_data.get('isTrial', False) else 0,
            subscription_data.get('pipelineStage', 'lead'),
            subscription_data.get('sourceFormName', ''),
            subscription_data.get('sourceSubmissionDate', ''),
            subscription_data.get('sourceIntakeId', ''),
            subscription_data.get('notes', ''),
            now,
            now
        ))
    
    # Update student's added_date if this subscription has an earlier source_submission_date
    if subscription_data.get('sourceSubmissionDate'):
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
        ''', (
            subscription_data.get('studentId', ''),
            subscription_data.get('studentId', ''),
            subscription_data.get('sourceSubmissionDate', '')
        ))
    
    conn.commit()
    conn.close()
    return subscription_id


def process_raw_intake_row(client, raw_row, row_index):
    """
    Process a single raw intake row - reads from Sheets, writes to SQLite
    
    Args:
        client: SheetsClient instance (for reading)
        raw_row: Dictionary with raw intake row data
        row_index: Row index in RawIntake (0-based, excluding header)
    
    Returns:
        Dictionary with success status and any error
    """
    try:
        sheet_name = getattr(config, 'RAW_INTAKE_SHEET_NAME', 'RawIntake')
        
        # Generate intake_id if missing
        intake_id = raw_row.get('intake_id', '')
        if not intake_id or str(intake_id).strip() == '':
            intake_id = generate_uuid()
            # Update in Google Sheet
            raw_intake_headers = client.get_headers(sheet_name)
            intake_id_col_idx = get_column_index(raw_intake_headers, 'intake_id')
            if intake_id_col_idx != -1:
                actual_row = row_index + 2
                client.update_cell(sheet_name, actual_row, intake_id_col_idx + 1, intake_id)
                raw_row['intake_id'] = intake_id
        else:
            intake_id = str(intake_id)
        
        # Upsert parent (SQLite)
        parent_id = upsert_parent({
            'phone': raw_row.get('Number', ''),
            'email': raw_row.get('Email', ''),
            'firstName': raw_row.get('First Name', ''),
            'lastName': raw_row.get('Last Name', ''),
            'preferredChannel': raw_row.get('Preferred', ''),
            'language': raw_row.get('Language', ''),
            'postalCode': raw_row.get('Postal Code', '')
        })
        
        # Parse and upsert students (SQLite)
        student_data_array = parse_students_from_raw_row(raw_row)
        student_ids = []
        
        for student_data in student_data_array:
            student_id = upsert_student({
                'parentId': parent_id,
                'firstName': student_data['firstName'],
                'lastName': student_data['lastName'],
                'ageText': student_data['ageText'],
                'ageYears': student_data['ageYears'],
                'programInterest': student_data['programInterest']
            })
            student_ids.append(student_id)
        
        # Create subscriptions for each student (SQLite)
        form_name = raw_row.get('Form Name', '')
        submission_date = raw_row.get('Submission Date', '')
        program = raw_row.get('Program', '')
        notes = raw_row.get('Notes', '')
        
        # Determine if this is a trial form
        is_trial = is_trial_form(form_name)
        
        for student_id in student_ids:
            if is_trial:
                # Trial form: extract instrument from form name
                instrument = extract_instrument_from_form_name(form_name)
                if instrument:
                    service_code = f"trial_{instrument}_30"
                    subscription_key = f"{student_id}::{service_code}"
                    
                    subscription_id = upsert_subscription({
                        'studentId': student_id,
                        'subscriptionKey': subscription_key,
                        'serviceCode': service_code,
                        'instrument': instrument,
                        'durationMin': 30,
                        'isTrial': True,
                        'pipelineStage': 'trial_scheduled',
                        'sourceFormName': form_name,
                        'sourceSubmissionDate': submission_date,
                        'sourceIntakeId': intake_id,
                        'notes': notes
                    })
                    
                    # Update student's added_date after creating subscription
                    # Note: This is already handled in upsert_subscription, but we ensure it's done
                    # The upsert_subscription function will update added_date automatically
            else:
                # Non-trial form: parse instruments from Program field
                instruments = parse_instruments_from_program(program)
                
                if not instruments:
                    # If no instruments found in general lead form, default to piano
                    instruments = ['piano']
                
                for instrument in instruments:
                    service_code = f"{instrument}_unknown"
                    subscription_key = f"{student_id}::{service_code}"
                    
                    subscription_id = upsert_subscription({
                        'studentId': student_id,
                        'subscriptionKey': subscription_key,
                        'serviceCode': service_code,
                        'instrument': instrument,
                        'durationMin': None,
                        'isTrial': False,
                        'pipelineStage': 'lead',
                        'sourceFormName': form_name,
                        'sourceSubmissionDate': submission_date,
                        'sourceIntakeId': intake_id,
                        'notes': notes
                    })
                    
                    # Update student's added_date after creating subscription
                    if subscription_id and submission_date:
                        conn = get_connection()
                        cursor = conn.cursor()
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
                        ''', (student_id, student_id, submission_date))
                        conn.commit()
                        conn.close()
        
        # Update parent status based on subscriptions
        conn = get_connection()
        cursor = conn.cursor()
        
        # Check if parent has any trial_scheduled subscriptions
        cursor.execute('''
            SELECT COUNT(*) FROM subscriptions sub
            JOIN students s ON sub.student_id = s.student_id
            WHERE s.parent_id = ? AND sub.pipeline_stage = 'trial_scheduled'
        ''', (parent_id,))
        trial_count = cursor.fetchone()[0]
        
        if trial_count > 0:
            # Update parent status to 'trial_scheduled' if they have scheduled trials
            cursor.execute('''
                UPDATE parents SET status = 'trial_scheduled', updated_at = ?
                WHERE parent_id = ? AND status = 'new'
            ''', (get_current_timestamp(), parent_id))
        
        # Mark as processed in SQLite
        cursor.execute('''
            INSERT OR REPLACE INTO raw_intake_processed 
            (row_index, intake_id, processing_status, processed_at, processing_error)
            VALUES (?, ?, 'processed', ?, NULL)
        ''', (row_index, intake_id, get_current_timestamp()))
        conn.commit()
        conn.close()
        
        # Also update Google Sheet status (optional, for visibility)
        # Skip if rate limited - data is already in SQLite
        try:
            raw_intake_headers = client.get_headers(sheet_name)
            processing_status_col_idx = get_column_index(raw_intake_headers, 'processing_status')
            processed_at_col_idx = get_column_index(raw_intake_headers, 'processed_at')
            actual_row = row_index + 2
            
            if processing_status_col_idx != -1:
                client.update_cell(sheet_name, actual_row, processing_status_col_idx + 1, 'processed')
            if processed_at_col_idx != -1:
                client.update_cell(sheet_name, actual_row, processed_at_col_idx + 1, get_current_timestamp())
        except Exception as e:
            # Rate limit or other error - data is already in SQLite, so continue
            pass
        
        return {
            'success': True,
            'error': None
        }
    
    except Exception as error:
        # Record error in SQLite
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT OR REPLACE INTO raw_intake_processed 
            (row_index, intake_id, processing_status, processed_at, processing_error)
            VALUES (?, ?, 'error', ?, ?)
        ''', (row_index, intake_id if 'intake_id' in locals() else '', get_current_timestamp(), str(error)))
        conn.commit()
        conn.close()
        
        return {
            'success': False,
            'error': str(error)
        }


def process_new_raw_intake(use_service_account=False, reprocess=False):
    """
    Main processing function - reads from Google Sheets, processes into SQLite
    This function is idempotent and safe to re-run
    
    Args:
        use_service_account: If True, use service account authentication
        reprocess: If True, reprocess all rows including already processed ones
    """
    # Initialize database
    init_database()
    
    # Initialize Google Sheets client (for reading only)
    client = SheetsClient(use_service_account=use_service_account)
    
    # Get RawIntake data from Google Sheets
    sheet_name = getattr(config, 'RAW_INTAKE_SHEET_NAME', 'RawIntake')
    headers = client.get_headers(sheet_name)
    rows = client.get_data_rows(sheet_name)
    
    if len(rows) == 0:
        print('No rows to process')
        return
    
    # Get processed rows from SQLite
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT row_index, intake_id FROM raw_intake_processed WHERE processing_status = "processed"')
    processed_rows = {row[0]: row[1] for row in cursor.fetchall()}
    conn.close()
    
    # Process each row
    processed_count = 0
    error_count = 0
    
    for i, row in enumerate(rows):
        # Pad row to match headers length
        while len(row) < len(headers):
            row.append('')
        
        row_obj = row_to_object(row, headers)
        
        # Check if already processed (unless reprocessing)
        if not reprocess and i in processed_rows:
            continue
        
        # Process the row
        result = process_raw_intake_row(client, row_obj, i)
        
        if result['success']:
            processed_count += 1
            print(f"✓ Processed row {i + 2}")
        else:
            error_count += 1
            print(f"✗ Error processing row {i + 2}: {result.get('error', 'Unknown error')}")
    
    print(f"\n{'='*50}")
    print(f"Processing complete: {processed_count} processed, {error_count} errors")
    print(f"{'='*50}")


if __name__ == '__main__':
    import sys
    # Check if service account flag is passed
    use_service_account = '--service-account' in sys.argv or hasattr(config, 'SERVICE_ACCOUNT_FILE')
    # Check if reprocess flag is passed
    reprocess = '--reprocess' in sys.argv
    if reprocess:
        print("Reprocessing all rows to update to new schema...")
    process_new_raw_intake(use_service_account=use_service_account, reprocess=reprocess)

