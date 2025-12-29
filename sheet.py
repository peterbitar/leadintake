"""
Sheet management and schema operations using Google Sheets API
"""

from sheets_api import SheetsClient


def ensure_raw_intake_schema(client, sheet_name=None):
    """Ensure RawIntake sheet has required columns"""
    if sheet_name is None:
        import config
        sheet_name = getattr(config, 'RAW_INTAKE_SHEET_NAME', 'RawIntake')
    """Ensure RawIntake sheet has required columns"""
    required_columns = [
        'Form Name',
        'Submission Date',
        'First Name',
        'Last Name',
        'Email',
        'Number',
        'Student',
        'Age',
        'Program',
        'Language',
        'Postal Code',
        'Lead',
        'Notes',
        'Preferred',
        'intake_id',
        'processing_status',
        'processed_at',
        'processing_error'
    ]
    
    headers = client.get_headers(sheet_name)
    
    # Check if headers exist, if not create them
    if len(headers) == 0 or (len(headers) > 0 and headers[0] == ''):
        client.write_range(sheet_name, 'A1', [required_columns])
        return
    
    # Find missing columns and add them
    missing_columns = []
    existing_headers = [h.strip() for h in headers]
    
    for col in required_columns:
        if col not in existing_headers:
            missing_columns.append(col)
    
    if len(missing_columns) > 0:
        start_col = len(existing_headers) + 1
        col_letter = _col_number_to_letter(start_col)
        range_name = f"{col_letter}1"
        client.write_range(sheet_name, range_name, [missing_columns])


def ensure_parents_schema(client, sheet_name='Parents'):
    """Ensure Parents sheet has required schema"""
    required_columns = [
        'parent_id',
        'primary_phone_e164',
        'primary_email',
        'first_name',
        'last_name',
        'preferred_channel',
        'language',
        'postal_code',
        'status',
        'created_at',
        'updated_at',
        'error'
    ]
    
    headers = client.get_headers(sheet_name)
    
    if len(headers) == 0 or (len(headers) > 0 and headers[0] == ''):
        client.write_range(sheet_name, 'A1', [required_columns])


def ensure_students_schema(client, sheet_name='Students'):
    """Ensure Students sheet has required schema"""
    required_columns = [
        'student_id',
        'parent_id',
        'first_name',
        'last_name',
        'age_text',
        'age_years',
        'program_interest',
        'pipeline_stage_rollup',
        'active_services',
        'inactive_services',
        'created_at',
        'updated_at'
    ]
    
    headers = client.get_headers(sheet_name)
    
    if len(headers) == 0 or (len(headers) > 0 and headers[0] == ''):
        client.write_range(sheet_name, 'A1', [required_columns])
    else:
        # Check for missing columns and add them
        existing_headers = [h.strip() for h in headers]
        missing_columns = []
        for col in required_columns:
            if col not in existing_headers:
                missing_columns.append(col)
        if missing_columns:
            start_col = len(existing_headers) + 1
            col_letter = _col_number_to_letter(start_col)
            range_name = f"{col_letter}1"
            client.write_range(sheet_name, range_name, [missing_columns])


def ensure_subscriptions_schema(client, sheet_name='Subscriptions'):
    """Ensure Subscriptions sheet has required schema"""
    required_columns = [
        'subscription_id',
        'student_id',
        'subscription_key',
        'service_code',
        'instrument',
        'duration_min',
        'is_trial',
        'pipeline_stage',
        'source_form_name',
        'source_submission_date',
        'source_intake_id',
        'notes',
        'created_at',
        'updated_at'
    ]
    
    headers = client.get_headers(sheet_name)
    
    if len(headers) == 0 or (len(headers) > 0 and headers[0] == ''):
        client.write_range(sheet_name, 'A1', [required_columns])
    else:
        # Check for missing columns and add them
        existing_headers = [h.strip() for h in headers]
        missing_columns = []
        for col in required_columns:
            if col not in existing_headers:
                missing_columns.append(col)
        if missing_columns:
            start_col = len(existing_headers) + 1
            col_letter = _col_number_to_letter(start_col)
            range_name = f"{col_letter}1"
            client.write_range(sheet_name, range_name, [missing_columns])


def initialize_schemas(client):
    """Initialize all sheet schemas"""
    import config
    raw_intake_sheet_name = getattr(config, 'RAW_INTAKE_SHEET_NAME', 'RawIntake')
    
    # Ensure sheets exist
    client.get_or_create_sheet(raw_intake_sheet_name)
    client.get_or_create_sheet('Parents')
    client.get_or_create_sheet('Students')
    client.get_or_create_sheet('Subscriptions')
    
    # Ensure schemas
    ensure_raw_intake_schema(client, raw_intake_sheet_name)
    ensure_parents_schema(client)
    ensure_students_schema(client)
    ensure_subscriptions_schema(client)


def get_column_index(headers, column_name):
    """
    Get column index by name from headers
    
    Args:
        headers: List of header names
        column_name: Name of the column
    
    Returns:
        Column index (0-based) or -1 if not found
    """
    try:
        return headers.index(column_name)
    except ValueError:
        return -1


def row_to_object(row, headers):
    """
    Convert row array to object using headers
    
    Args:
        row: Row data array
        headers: Header names
    
    Returns:
        Dictionary with header keys
    """
    obj = {}
    for i in range(min(len(headers), len(row))):
        obj[headers[i]] = row[i]
    return obj


def _col_number_to_letter(col_num):
    """Convert column number (1-based) to letter (A, B, ..., Z, AA, ...)"""
    result = ""
    while col_num > 0:
        col_num -= 1
        result = chr(65 + (col_num % 26)) + result
        col_num //= 26
    return result

