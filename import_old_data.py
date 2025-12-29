#!/usr/bin/env python3
"""
Import old client data from Google Sheets and update existing records
Matches by phone/email to avoid duplicates
"""

from sheets_api import SheetsClient
from database import get_connection, init_database
from util import normalize_phone_e164, normalize_email, get_current_timestamp
from sheet import get_column_index, row_to_object
import config


def find_parent_by_phone_or_email(phone_e164, email):
    """Find existing parent in SQLite by phone or email"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Try phone first
    if phone_e164:
        cursor.execute('SELECT * FROM parents WHERE primary_phone_e164 = ?', (phone_e164,))
        parent = cursor.fetchone()
        if parent:
            conn.close()
            return dict(parent)
    
    # Try email
    if email:
        cursor.execute('SELECT * FROM parents WHERE primary_email = ?', (email,))
        parent = cursor.fetchone()
        if parent:
            conn.close()
            return dict(parent)
    
    conn.close()
    return None


def update_parent_from_old_data(parent_id, old_data_row, old_headers):
    """
    Update parent record with data from old data sheet
    Only updates fields that are present in old data and not empty
    """
    conn = get_connection()
    cursor = conn.cursor()
    
    # Map old data columns to our schema
    updates = {}
    timestamp = get_current_timestamp()
    
    # Common column name mappings
    column_mappings = {
        'first_name': ['first_name', 'first name', 'firstname', 'name'],
        'last_name': ['last_name', 'last name', 'lastname'],
        'primary_email': ['email', 'primary_email', 'e-mail'],
        'primary_phone_e164': ['phone', 'primary_phone_e164', 'phone_e164', 'number', 'tel'],
        'language': ['language', 'lang'],
        'postal_code': ['postal_code', 'postal code', 'zip', 'zipcode'],
        'preferred_channel': ['preferred_channel', 'preferred', 'preferred channel', 'channel'],
        'status': ['status', 'client_status', 'state']
    }
    
    # Find matching columns
    for db_field, possible_names in column_mappings.items():
        for old_col in old_headers:
            if old_col.lower().strip() in [n.lower() for n in possible_names]:
                value = old_data_row.get(old_col, '').strip()
                if value:
                    # Normalize phone and email
                    if db_field == 'primary_phone_e164':
                        value = normalize_phone_e164(value)
                        if not value:
                            continue
                    elif db_field == 'primary_email':
                        value = normalize_email(value)
                        if not value:
                            continue
                    
                    updates[db_field] = value
                break
    
    # Build update query
    if not updates:
        conn.close()
        return False
    
    # Don't update status if it's more advanced than what we have
    # (e.g., don't downgrade from 'trial_scheduled' to 'new')
    if 'status' in updates:
        cursor.execute('SELECT status FROM parents WHERE parent_id = ?', (parent_id,))
        current_status = cursor.fetchone()
        if current_status:
            current = current_status[0]
            new_status = updates['status']
            # Status hierarchy: new < trial_scheduled < active
            status_hierarchy = {'new': 0, 'trial_scheduled': 1, 'active': 2}
            current_level = status_hierarchy.get(current, -1)
            new_level = status_hierarchy.get(new_status, -1)
            if new_level < current_level:
                # Don't downgrade status
                del updates['status']
    
    # Add updated_at
    updates['updated_at'] = timestamp
    
    # Build SQL update
    set_clauses = []
    values = []
    for field, value in updates.items():
        set_clauses.append(f"{field} = ?")
        values.append(value)
    
    values.append(parent_id)
    
    sql = f"UPDATE parents SET {', '.join(set_clauses)} WHERE parent_id = ?"
    cursor.execute(sql, values)
    
    updated = cursor.rowcount > 0
    conn.commit()
    conn.close()
    
    return updated


def import_old_data(sheet_name='Old Data', use_service_account=True):
    """
    Import old client data from Google Sheets and update existing records
    
    Args:
        sheet_name: Name of the sheet containing old data
        use_service_account: Whether to use service account authentication
    """
    print("=" * 60)
    print(f"Importing old data from sheet: {sheet_name}")
    print("=" * 60)
    
    # Initialize database
    init_database()
    
    # Initialize Google Sheets client
    client = SheetsClient(use_service_account=use_service_account)
    
    # Check if sheet exists
    try:
        headers = client.get_headers(sheet_name)
        if not headers:
            print(f"❌ Sheet '{sheet_name}' not found or empty")
            return
    except Exception as e:
        print(f"❌ Error accessing sheet '{sheet_name}': {e}")
        print("\nAvailable sheets:")
        try:
            sheets = client.service.spreadsheets().get(spreadsheetId=config.SPREADSHEET_ID).execute()
            for s in sheets.get('sheets', []):
                print(f"  - {s['properties']['title']}")
        except:
            pass
        return
    
    # Get all rows from old data sheet
    rows = client.get_data_rows(sheet_name)
    
    if len(rows) == 0:
        print(f"❌ No data rows found in '{sheet_name}'")
        return
    
    print(f"✓ Found {len(rows)} rows in old data sheet")
    print(f"✓ Headers: {', '.join(headers[:10])}{'...' if len(headers) > 10 else ''}\n")
    
    # Process each row
    updated_count = 0
    not_found_count = 0
    error_count = 0
    
    for i, row in enumerate(rows):
        # Pad row to match headers length
        while len(row) < len(headers):
            row.append('')
        
        row_obj = row_to_object(row, headers)
        
        # Extract phone and email for matching
        phone = None
        email = None
        
        # Try to find phone in various column names
        for col in headers:
            col_lower = col.lower().strip()
            if col_lower in ['phone', 'number', 'tel', 'phone_e164', 'primary_phone_e164']:
                phone = row_obj.get(col, '').strip()
                if phone:
                    break
        
        # Try to find email in various column names
        for col in headers:
            col_lower = col.lower().strip()
            if col_lower in ['email', 'e-mail', 'primary_email']:
                email = row_obj.get(col, '').strip()
                if email:
                    break
        
        # Normalize
        phone_e164 = normalize_phone_e164(phone) if phone else None
        email_norm = normalize_email(email) if email else None
        
        if not phone_e164 and not email_norm:
            print(f"⚠ Row {i + 2}: No phone or email found, skipping")
            not_found_count += 1
            continue
        
        # Find existing parent
        existing = find_parent_by_phone_or_email(phone_e164, email_norm)
        
        if not existing:
            print(f"⚠ Row {i + 2}: No matching parent found (phone: {phone_e164 or 'N/A'}, email: {email_norm or 'N/A'})")
            not_found_count += 1
            continue
        
        # Update parent with old data
        try:
            updated = update_parent_from_old_data(existing['parent_id'], row_obj, headers)
            if updated:
                name = f"{existing.get('first_name', '')} {existing.get('last_name', '')}".strip()
                print(f"✓ Row {i + 2}: Updated {name} ({existing['parent_id'][:8]}...)")
                updated_count += 1
            else:
                print(f"⚠ Row {i + 2}: No updates needed")
        except Exception as e:
            print(f"✗ Row {i + 2}: Error updating - {e}")
            error_count += 1
    
    print("\n" + "=" * 60)
    print("Import Summary:")
    print(f"  ✓ Updated: {updated_count}")
    print(f"  ⚠ Not found: {not_found_count}")
    print(f"  ✗ Errors: {error_count}")
    print("=" * 60)


if __name__ == '__main__':
    import sys
    
    sheet_name = 'Old Data'
    use_service_account = True
    
    # Allow sheet name to be passed as argument
    if len(sys.argv) > 1:
        sheet_name = sys.argv[1]
    
    # Allow --oauth flag to use OAuth2 instead of service account
    if '--oauth' in sys.argv:
        use_service_account = False
    
    import_old_data(sheet_name, use_service_account)

