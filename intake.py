"""
Parent deduplication and upsert logic
"""

from sheets_api import SheetsClient
from util import normalize_phone_e164, normalize_email, get_current_timestamp
from sheet import get_column_index, row_to_object


def find_existing_parent(client, sheet_name, phone_e164, email):
    """
    Find existing parent by phone or email
    
    Args:
        client: SheetsClient instance
        sheet_name: Name of Parents sheet
        phone_e164: Normalized phone in E.164 format
        email: Normalized email
    
    Returns:
        Dictionary with row_index and data, or None if not found
    """
    headers = client.get_headers(sheet_name)
    rows = client.get_data_rows(sheet_name)
    
    phone_col_idx = get_column_index(headers, 'primary_phone_e164')
    email_col_idx = get_column_index(headers, 'primary_email')
    
    if phone_col_idx == -1 or email_col_idx == -1:
        return None
    
    for i, row in enumerate(rows):
        # Pad row to match headers length
        while len(row) < len(headers):
            row.append('')
        
        row_phone = normalize_phone_e164(str(row[phone_col_idx])) if row[phone_col_idx] else None
        row_email = normalize_email(str(row[email_col_idx])) if row[email_col_idx] else None
        
        # Match by phone (E.164)
        if phone_e164 and row_phone and phone_e164 == row_phone:
            return {
                'row_index': i,
                'data': row_to_object(row, headers)
            }
        
        # Match by email
        if email and row_email and email == row_email:
            return {
                'row_index': i,
                'data': row_to_object(row, headers)
            }
    
    return None


def upsert_parent(client, sheet_name, parent_data):
    """
    Upsert a parent record
    
    Args:
        client: SheetsClient instance
        sheet_name: Name of Parents sheet
        parent_data: Dictionary with parent data
    
    Returns:
        parent_id string
    """
    phone_e164 = normalize_phone_e164(parent_data.get('phone', ''))
    email = normalize_email(parent_data.get('email', ''))
    
    # Find existing parent
    existing = find_existing_parent(client, sheet_name, phone_e164, email)
    
    headers = client.get_headers(sheet_name)
    now = get_current_timestamp()
    
    if existing:
        # Update existing parent
        row = existing['data']
        row_index = existing['row_index']
        
        # Update fields (preserve existing values if new ones are empty)
        updated_row = []
        for header in headers:
            value = row.get(header, '')
            
            if header == 'primary_phone_e164':
                value = phone_e164 or value or ''
            elif header == 'primary_email':
                value = email or value or ''
            elif header == 'first_name':
                value = parent_data.get('firstName', '') or value or ''
            elif header == 'last_name':
                value = parent_data.get('lastName', '') or value or ''
            elif header == 'preferred_channel':
                value = parent_data.get('preferredChannel', '') or value or ''
            elif header == 'language':
                value = parent_data.get('language', '') or value or ''
            elif header == 'postal_code':
                value = parent_data.get('postalCode', '') or value or ''
            elif header == 'status':
                value = row.get('status', 'new') or 'new'
            elif header == 'updated_at':
                value = now
            elif header == 'error':
                value = ''  # Clear error on update
            # Keep existing for: parent_id, created_at
        
            updated_row.append(value)
        
        # Update the row (row_index is 0-based, actual row is row_index + 2)
        actual_row = row_index + 2
        range_name = f"A{actual_row}:{_col_number_to_letter(len(headers))}{actual_row}"
        client.write_range(sheet_name, range_name, [updated_row])
        
        return row.get('parent_id', '')
    else:
        # Create new parent
        parent_id = _generate_uuid()
        new_row = []
        
        for header in headers:
            if header == 'parent_id':
                new_row.append(parent_id)
            elif header == 'primary_phone_e164':
                new_row.append(phone_e164 or '')
            elif header == 'primary_email':
                new_row.append(email or '')
            elif header == 'first_name':
                new_row.append(parent_data.get('firstName', ''))
            elif header == 'last_name':
                new_row.append(parent_data.get('lastName', ''))
            elif header == 'preferred_channel':
                new_row.append(parent_data.get('preferredChannel', ''))
            elif header == 'language':
                new_row.append(parent_data.get('language', ''))
            elif header == 'postal_code':
                new_row.append(parent_data.get('postalCode', ''))
            elif header == 'status':
                new_row.append('new')
            elif header == 'created_at':
                new_row.append(now)
            elif header == 'updated_at':
                new_row.append(now)
            elif header == 'error':
                new_row.append('')
            else:
                new_row.append('')
        
        client.append_rows(sheet_name, [new_row])
        return parent_id


def get_parent_by_id(client, sheet_name, parent_id):
    """
    Get parent by ID
    
    Args:
        client: SheetsClient instance
        sheet_name: Name of Parents sheet
        parent_id: Parent ID
    
    Returns:
        Parent dictionary or None
    """
    headers = client.get_headers(sheet_name)
    rows = client.get_data_rows(sheet_name)
    
    parent_id_col_idx = get_column_index(headers, 'parent_id')
    if parent_id_col_idx == -1:
        return None
    
    for row in rows:
        # Pad row to match headers length
        while len(row) < len(headers):
            row.append('')
        
        if row[parent_id_col_idx] and str(row[parent_id_col_idx]) == parent_id:
            return row_to_object(row, headers)
    
    return None


def _generate_uuid():
    """Generate UUID"""
    from util import generate_uuid
    return generate_uuid()


def _col_number_to_letter(col_num):
    """Convert column number (1-based) to letter"""
    result = ""
    while col_num > 0:
        col_num -= 1
        result = chr(65 + (col_num % 26)) + result
        col_num //= 26
    return result

