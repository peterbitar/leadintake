"""
Main processing function for RawIntake data using Google Sheets API
"""

from sheets_api import SheetsClient
from sheet import initialize_schemas, get_column_index, row_to_object
from intake import upsert_parent
from students import parse_students_from_raw_row, upsert_student
from util import generate_uuid, get_current_timestamp
import config


def find_existing_subscription(client, sheet_name, subscription_key, student_id=None, source_intake_id=None):
    """
    Find existing subscription by subscription_key, or fallback to student_id + source_intake_id
    
    Args:
        client: SheetsClient instance
        sheet_name: Name of Subscriptions sheet
        subscription_key: Subscription key (student_id + "::" + service_code)
        student_id: Student ID (for fallback matching with old data)
        source_intake_id: Source intake ID (for fallback matching with old data)
    
    Returns:
        Dictionary with row_index and data, or None if not found
    """
    headers = client.get_headers(sheet_name)
    rows = client.get_data_rows(sheet_name)
    
    subscription_key_col_idx = get_column_index(headers, 'subscription_key')
    student_id_col_idx = get_column_index(headers, 'student_id')
    source_intake_id_col_idx = get_column_index(headers, 'source_intake_id')
    
    for i, row in enumerate(rows):
        # Pad row to match headers length
        while len(row) < len(headers):
            row.append('')
        
        # First try: match by subscription_key (new schema)
        if subscription_key_col_idx != -1 and subscription_key_col_idx < len(row):
            row_subscription_key = str(row[subscription_key_col_idx]) if row[subscription_key_col_idx] else ''
            if row_subscription_key == subscription_key:
                return {
                    'row_index': i,
                    'data': row_to_object(row, headers)
                }
        
        # Fallback: match by student_id + source_intake_id (for old data migration)
        if student_id and source_intake_id:
            if student_id_col_idx != -1 and source_intake_id_col_idx != -1:
                row_student_id = str(row[student_id_col_idx]) if student_id_col_idx < len(row) and row[student_id_col_idx] else ''
                row_source_intake_id = str(row[source_intake_id_col_idx]) if source_intake_id_col_idx < len(row) and row[source_intake_id_col_idx] else ''
                
                # Only match if subscription_key is empty (old data that needs migration)
                row_subscription_key = ''
                if subscription_key_col_idx != -1 and subscription_key_col_idx < len(row):
                    row_subscription_key = str(row[subscription_key_col_idx]) if row[subscription_key_col_idx] else ''
                
                if (row_student_id == student_id and 
                    row_source_intake_id == source_intake_id and 
                    not row_subscription_key):
                    return {
                        'row_index': i,
                        'data': row_to_object(row, headers)
                    }
    
    return None


def upsert_subscription(client, sheet_name, subscription_data):
    """
    Create or update subscription using subscription_key for deduplication
    
    Args:
        client: SheetsClient instance
        sheet_name: Name of Subscriptions sheet
        subscription_data: Dictionary with subscription data
    
    Returns:
        subscription_id string
    """
    subscription_key = subscription_data.get('subscriptionKey', '')
    if not subscription_key:
        return None
    
    existing = find_existing_subscription(
        client, 
        sheet_name, 
        subscription_key,
        student_id=subscription_data.get('studentId', ''),
        source_intake_id=subscription_data.get('sourceIntakeId', '')
    )
    
    headers = client.get_headers(sheet_name)
    now = get_current_timestamp()
    
    if existing:
        # Subscription exists - update it with new schema data if needed
        existing_data = existing['data']
        existing_id = existing_data.get('subscription_id', '')
        row_index = existing['row_index']
        
        # Check if this row needs migration
        # Old data might have wrong values in subscription_key/service_code columns
        existing_subscription_key = str(existing_data.get('subscription_key', '')).strip()
        existing_service_code = str(existing_data.get('service_code', '')).strip()
        
        # Detect old data: if subscription_key contains "lead_form" or "trial" (old type values)
        # or if service_code contains "lead" or "trial_booked" (old status values)
        needs_migration = (
            not existing_subscription_key or 
            existing_subscription_key in ['lead_form', 'trial'] or
            existing_service_code in ['lead', 'trial_booked'] or
            (existing_subscription_key and '::' not in existing_subscription_key)  # New format has "::"
        )
        
        if needs_migration:
            # Update the row with new schema data
            updated_row = []
            for header in headers:
                if header == 'subscription_key':
                    updated_row.append(subscription_key)
                elif header == 'service_code':
                    updated_row.append(subscription_data.get('serviceCode', ''))
                elif header == 'instrument':
                    updated_row.append(subscription_data.get('instrument', ''))
                elif header == 'duration_min':
                    duration = subscription_data.get('durationMin')
                    updated_row.append(duration if duration is not None else '')
                elif header == 'is_trial':
                    updated_row.append(subscription_data.get('isTrial', False))
                elif header == 'pipeline_stage':
                    updated_row.append(subscription_data.get('pipelineStage', 'lead'))
                elif header == 'updated_at':
                    updated_row.append(now)
                # Preserve important existing data
                elif header in ['subscription_id', 'student_id', 'source_intake_id', 
                               'source_form_name', 'source_submission_date', 'notes', 'created_at']:
                    existing_value = existing_data.get(header, '')
                    updated_row.append(existing_value)
                # Clear old schema columns if they exist
                elif header in ['type', 'status', 'instrument_or_program']:
                    updated_row.append('')
                else:
                    # Keep other existing values
                    existing_value = existing_data.get(header, '')
                    updated_row.append(existing_value)
            
            # Update the row
            actual_row = row_index + 2  # +1 for header, +1 for 0-based index
            range_name = f"A{actual_row}:{_col_number_to_letter(len(headers))}{actual_row}"
            try:
                client.write_range(sheet_name, range_name, [updated_row])
            except Exception as e:
                print(f"Warning: Could not update row {actual_row}: {e}")
        
        return existing_id
    else:
        # Create new subscription with all columns (handles both old and new schemas)
        subscription_id = generate_uuid()
        new_row = []
        
        for header in headers:
            if header == 'subscription_id':
                new_row.append(subscription_id)
            elif header == 'student_id':
                new_row.append(subscription_data.get('studentId', ''))
            elif header == 'subscription_key':
                new_row.append(subscription_key)
            elif header == 'service_code':
                new_row.append(subscription_data.get('serviceCode', ''))
            elif header == 'instrument':
                new_row.append(subscription_data.get('instrument', ''))
            elif header == 'duration_min':
                duration = subscription_data.get('durationMin')
                new_row.append(duration if duration is not None else '')
            elif header == 'is_trial':
                new_row.append(subscription_data.get('isTrial', False))
            elif header == 'pipeline_stage':
                new_row.append(subscription_data.get('pipelineStage', 'lead'))
            elif header == 'source_form_name':
                new_row.append(subscription_data.get('sourceFormName', ''))
            elif header == 'source_submission_date':
                new_row.append(subscription_data.get('sourceSubmissionDate', ''))
            elif header == 'source_intake_id':
                new_row.append(subscription_data.get('sourceIntakeId', ''))
            elif header == 'notes':
                new_row.append(subscription_data.get('notes', ''))
            elif header == 'created_at':
                new_row.append(now)
            elif header == 'updated_at':
                new_row.append(now)
            # Handle old schema columns (for backward compatibility during migration)
            elif header in ['type', 'status', 'instrument_or_program']:
                # Leave empty for old columns - they're deprecated
                new_row.append('')
            else:
                new_row.append('')
        
        client.append_rows(sheet_name, [new_row])
        return subscription_id


def extract_instrument_from_form_name(form_name):
    """
    Extract instrument from form name (for trial forms)
    
    Args:
        form_name: Form name string
    
    Returns:
        'drum', 'piano', 'guitar', or None
    """
    if not form_name:
        return None
    
    form_name_lower = str(form_name).lower()
    
    if 'drum' in form_name_lower:
        return 'drum'
    elif 'piano' in form_name_lower:
        return 'piano'
    elif 'guitar' in form_name_lower:
        return 'guitar'
    
    return None


def parse_instruments_from_program(program):
    """
    Parse instruments from Program field (for non-trial forms)
    
    Args:
        program: Program string (may contain comma-separated values)
    
    Returns:
        List of instruments: ['drum', 'piano', 'guitar']
    """
    if not program:
        return []
    
    program_lower = str(program).lower()
    instruments = []
    
    # Split by comma
    parts = [p.strip() for p in program_lower.split(',')]
    
    for part in parts:
        if 'drum' in part or 'batterie' in part:
            if 'drum' not in instruments:
                instruments.append('drum')
        elif 'piano' in part:
            if 'piano' not in instruments:
                instruments.append('piano')
        elif 'guitar' in part or 'guitare' in part:
            if 'guitar' not in instruments:
                instruments.append('guitar')
    
    return instruments


def is_trial_form(form_name):
    """
    Check if form is a trial form
    
    Args:
        form_name: Form name string
    
    Returns:
        True if form name contains "trial" (case-insensitive)
    """
    if not form_name:
        return False
    return 'trial' in str(form_name).lower()


def process_raw_intake_row(client, raw_row, row_index):
    """
    Process a single raw intake row
    
    Args:
        client: SheetsClient instance
        raw_row: Dictionary with raw intake row data
        row_index: Row index in RawIntake (0-based, excluding header)
    
    Returns:
        Dictionary with success status and any error
    """
    try:
        sheet_name = getattr(config, 'RAW_INTAKE_SHEET_NAME', 'RawIntake')
        parents_sheet = 'Parents'
        students_sheet = 'Students'
        subscriptions_sheet = 'Subscriptions'
        
        # Get headers
        raw_intake_headers = client.get_headers(sheet_name)
        
        # Generate intake_id if missing
        intake_id = raw_row.get('intake_id', '')
        if not intake_id or str(intake_id).strip() == '':
            intake_id = generate_uuid()
            intake_id_col_idx = get_column_index(raw_intake_headers, 'intake_id')
            if intake_id_col_idx != -1:
                actual_row = row_index + 2  # +1 for header, +1 for 0-based index
                col_letter = _col_number_to_letter(intake_id_col_idx + 1)
                client.update_cell(sheet_name, actual_row, intake_id_col_idx + 1, intake_id)
                raw_row['intake_id'] = intake_id
        else:
            intake_id = str(intake_id)
        
        # Upsert parent
        parent_id = upsert_parent(client, parents_sheet, {
            'phone': raw_row.get('Number', ''),
            'email': raw_row.get('Email', ''),
            'firstName': raw_row.get('First Name', ''),
            'lastName': raw_row.get('Last Name', ''),
            'preferredChannel': raw_row.get('Preferred', ''),
            'language': raw_row.get('Language', ''),
            'postalCode': raw_row.get('Postal Code', '')
        })
        
        # Parse and upsert students
        student_data_array = parse_students_from_raw_row(raw_row)
        student_ids = []
        
        for student_data in student_data_array:
            student_id = upsert_student(client, students_sheet, {
                'parentId': parent_id,
                'firstName': student_data['firstName'],
                'lastName': student_data['lastName'],
                'ageText': student_data['ageText'],
                'ageYears': student_data['ageYears'],
                'programInterest': student_data['programInterest']
            })
            student_ids.append(student_id)
        
        # Create subscriptions for each student
        form_name = raw_row.get('Form Name', '')
        submission_date = raw_row.get('Submission Date', '')
        program = raw_row.get('Program', '')
        notes = raw_row.get('Notes', '')
        
        # Determine if this is a trial form
        is_trial = is_trial_form(form_name)
        has_trial = False
        
        for student_id in student_ids:
            if is_trial:
                # Trial form: extract instrument from form name
                instrument = extract_instrument_from_form_name(form_name)
                if instrument:
                    has_trial = True
                    service_code = f"trial_{instrument}_30"
                    subscription_key = f"{student_id}::{service_code}"
                    
                    upsert_subscription(client, subscriptions_sheet, {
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
            else:
                # Non-trial form: parse instruments from Program field
                instruments = parse_instruments_from_program(program)
                
                if not instruments:
                    # If no instruments found in general lead form, default to piano
                    instruments = ['piano']
                
                for instrument in instruments:
                    service_code = f"{instrument}_unknown"
                    subscription_key = f"{student_id}::{service_code}"
                    
                    upsert_subscription(client, subscriptions_sheet, {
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
        
        # Update parent status if trial was scheduled
        if has_trial:
            # Update parent status to trial_scheduled if currently 'new'
            headers = client.get_headers(parents_sheet)
            status_col_idx = get_column_index(headers, 'parent_id')
            if status_col_idx != -1:
                # Find parent row
                rows = client.get_data_rows(parents_sheet)
                parent_id_col_idx = get_column_index(headers, 'parent_id')
                status_col_idx = get_column_index(headers, 'status')
                for i, row in enumerate(rows):
                    while len(row) < len(headers):
                        row.append('')
                    if parent_id_col_idx < len(row) and str(row[parent_id_col_idx]) == parent_id:
                        # Check if status is 'new' before updating
                        current_status = ''
                        if status_col_idx < len(row):
                            current_status = str(row[status_col_idx]).lower()
                        if current_status == 'new':
                            actual_row = i + 2
                            client.update_cell(parents_sheet, actual_row, status_col_idx + 1, 'trial_scheduled')
                        break
        
        # Mark row as processed
        processing_status_col_idx = get_column_index(raw_intake_headers, 'processing_status')
        processed_at_col_idx = get_column_index(raw_intake_headers, 'processed_at')
        processing_error_col_idx = get_column_index(raw_intake_headers, 'processing_error')
        actual_row = row_index + 2  # +1 for header, +1 for 0-based index
        
        if processing_status_col_idx != -1:
            client.update_cell(sheet_name, actual_row, processing_status_col_idx + 1, 'processed')
        if processed_at_col_idx != -1:
            client.update_cell(sheet_name, actual_row, processed_at_col_idx + 1, get_current_timestamp())
        if processing_error_col_idx != -1:
            client.update_cell(sheet_name, actual_row, processing_error_col_idx + 1, '')
        
        return {
            'success': True,
            'error': None
        }
    
    except Exception as error:
        return {
            'success': False,
            'error': str(error)
        }


def process_new_raw_intake(use_service_account=False, reprocess=False):
    """
    Main processing function - processes all new RawIntake rows
    This function is idempotent and safe to re-run
    
    Args:
        use_service_account: If True, use service account authentication
        reprocess: If True, reprocess all rows including already processed ones
    """
    import time
    from googleapiclient.errors import HttpError
    
    # Initialize client
    client = SheetsClient(use_service_account=use_service_account)
    
    # Initialize schemas
    initialize_schemas(client)
    
    # Get RawIntake data
    sheet_name = getattr(config, 'RAW_INTAKE_SHEET_NAME', 'RawIntake')
    headers = client.get_headers(sheet_name)
    rows = client.get_data_rows(sheet_name)
    
    if len(rows) == 0:
        print('No rows to process')
        return
    
    # Find column indices
    processing_status_col_idx = get_column_index(headers, 'processing_status')
    processing_error_col_idx = get_column_index(headers, 'processing_error')
    
    if processing_status_col_idx == -1:
        print('processing_status column not found')
        return
    
    # Process each row with automatic retry on rate limits
    processed_count = 0
    error_count = 0
    max_retries = 5
    retry_delay = 65  # Wait 65 seconds for quota reset (60 req/min limit)
    
    i = 0
    while i < len(rows):
        row = rows[i]
        # Pad row to match headers length
        while len(row) < len(headers):
            row.append('')
        
        row_obj = row_to_object(row, headers)
        
        # Check if already processed
        processing_status = row[processing_status_col_idx] if processing_status_col_idx < len(row) else ''
        if not reprocess and processing_status and str(processing_status).strip().lower() == 'processed':
            i += 1
            continue  # Skip already processed rows unless reprocessing
        
        # Process the row with retry logic
        retry_count = 0
        success = False
        
        while retry_count < max_retries and not success:
            try:
                result = process_raw_intake_row(client, row_obj, i)
                
                if result['success']:
                    processed_count += 1
                    success = True
                    print(f"✓ Processed row {i + 2}")
                else:
                    error_msg = result.get('error', 'Unknown error')
                    # Check if it's a rate limit error
                    if '429' in str(error_msg) or 'quota' in str(error_msg).lower() or 'rate limit' in str(error_msg).lower():
                        retry_count += 1
                        if retry_count < max_retries:
                            print(f"Rate limit hit on row {i + 2}, waiting {retry_delay} seconds before retry {retry_count}/{max_retries}...")
                            time.sleep(retry_delay)
                            continue
                    # Not a rate limit error, record it
                    error_count += 1
                    if processing_error_col_idx != -1:
                        actual_row = i + 2
                        try:
                            client.update_cell(sheet_name, actual_row, processing_error_col_idx + 1, error_msg)
                            if processing_status_col_idx != -1:
                                client.update_cell(sheet_name, actual_row, processing_status_col_idx + 1, 'error')
                        except:
                            pass  # If we can't write the error, continue
                    print(f"✗ Error processing row {i + 2}: {error_msg}")
                    success = True  # Move on even if error
                    
            except HttpError as error:
                if error.resp.status == 429:  # Rate limit
                    retry_count += 1
                    if retry_count < max_retries:
                        print(f"Rate limit hit on row {i + 2}, waiting {retry_delay} seconds before retry {retry_count}/{max_retries}...")
                        time.sleep(retry_delay)
                        continue
                    else:
                        print(f"✗ Max retries reached for row {i + 2}, moving on...")
                        error_count += 1
                        success = True
                else:
                    print(f"✗ Error processing row {i + 2}: {error}")
                    error_count += 1
                    success = True
            except Exception as error:
                print(f"✗ Unexpected error processing row {i + 2}: {error}")
                error_count += 1
                success = True
        
        i += 1
    
    print(f"\n{'='*50}")
    print(f"Processing complete: {processed_count} processed, {error_count} errors")
    print(f"{'='*50}")


def _col_number_to_letter(col_num):
    """Convert column number (1-based) to letter"""
    result = ""
    while col_num > 0:
        col_num -= 1
        result = chr(65 + (col_num % 26)) + result
        col_num //= 26
    return result


if __name__ == '__main__':
    import sys
    # Check if service account flag is passed
    use_service_account = '--service-account' in sys.argv or hasattr(config, 'SERVICE_ACCOUNT_FILE')
    # Check if reprocess flag is passed
    reprocess = '--reprocess' in sys.argv
    if reprocess:
        print("Reprocessing all rows to update to new schema...")
    process_new_raw_intake(use_service_account=use_service_account, reprocess=reprocess)

