#!/usr/bin/env python3
"""
Import old client data from Excel file and update existing records
Matches by phone/email to avoid duplicates
"""

import pandas as pd
from database import get_connection, init_database
from util import normalize_phone_e164, normalize_email, get_current_timestamp, generate_uuid
from students_db import upsert_student
from main_db import upsert_subscription
import os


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


def find_parent_by_name(name):
    """Find existing parent by name (fuzzy match)"""
    if not name:
        return None
    
    conn = get_connection()
    cursor = conn.cursor()
    
    # Split name into parts
    name_parts = [p.strip() for p in str(name).split() if p.strip()]
    if len(name_parts) < 1:
        conn.close()
        return None
    
    # Try exact match first (first name + last name)
    if len(name_parts) >= 2:
        first = name_parts[0]
        last = ' '.join(name_parts[1:])
        cursor.execute('''
            SELECT * FROM parents 
            WHERE LOWER(first_name) = LOWER(?) AND LOWER(last_name) = LOWER(?)
        ''', (first, last))
        parent = cursor.fetchone()
        if parent:
            conn.close()
            return dict(parent)
    
    # Try first name only
    first = name_parts[0]
    cursor.execute('SELECT * FROM parents WHERE LOWER(first_name) = LOWER(?)', (first,))
    parent = cursor.fetchone()
    if parent:
        conn.close()
        return dict(parent)
    
    conn.close()
    return None


def create_parent_from_excel_row(row_data, parent_name):
    """
    Create a new parent record from Excel row data
    
    Args:
        row_data: Pandas Series with row data
        parent_name: Parent name string
    
    Returns:
        parent_id string or None if creation failed
    """
    conn = get_connection()
    cursor = conn.cursor()
    
    # Split parent name
    name_parts = [p.strip() for p in str(parent_name).split() if p.strip()]
    if len(name_parts) < 1:
        conn.close()
        return None
    
    first_name = name_parts[0]
    last_name = ' '.join(name_parts[1:]) if len(name_parts) > 1 else ''
    
    # Extract other fields
    phone = None
    email = None
    status = 'new'
    
    # Try to find phone
    for col in row_data.index:
        col_lower = str(col).lower().strip()
        if col_lower in ['phone', 'number', 'tel', 'phone_e164', 'primary_phone_e164', 'telephone', 'mobile', 'cell']:
            val = row_data[col]
            if pd.notna(val):
                phone = str(val).strip()
                if phone:
                    break
    
    # Try to find email
    for col in row_data.index:
        col_lower = str(col).lower().strip()
        if col_lower in ['email', 'e-mail', 'primary_email', 'e_mail', 'email_address']:
            val = row_data[col]
            if pd.notna(val):
                email = str(val).strip()
                if email:
                    break
    
    # Try to find status
    for col in row_data.index:
        col_lower = str(col).lower().strip()
        if col_lower in ['status', 'client_status', 'state', 'client_state', 'stage']:
            val = row_data[col]
            if pd.notna(val):
                status_val = str(val).strip().lower()
                # Map common status values from Excel to database
                if 'active' in status_val:
                    status = 'active'
                elif 'trial' in status_val or 'scheduled' in status_val:
                    status = 'trial_scheduled'
                elif 'inactive' in status_val:
                    status = 'stopped'  # Inactive should map to stopped
                elif 'lost' in status_val:
                    status = 'lost'
                elif 'stopped' in status_val:
                    status = 'stopped'
                elif 'new' in status_val or 'lead' in status_val:
                    status = 'new'
                break
    
    # Normalize phone and email
    phone_e164 = normalize_phone_e164(phone) if phone else None
    email_norm = normalize_email(email) if email else None
    
    # Create parent
    parent_id = generate_uuid()
    now = get_current_timestamp()
    
    cursor.execute('''
        INSERT INTO parents (
            parent_id, primary_phone_e164, primary_email, first_name, last_name,
            preferred_channel, language, postal_code, status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        parent_id,
        phone_e164,
        email_norm,
        first_name,
        last_name,
        None,  # preferred_channel
        None,  # language
        None,  # postal_code
        status,
        now,
        now
    ))
    
    conn.commit()
    conn.close()
    
    return parent_id


def create_or_update_student_from_excel_row(row_data, parent_id):
    """
    Create or update a student record from Excel row data
    
    Args:
        row_data: Pandas Series with row data
        parent_id: Parent ID to associate student with
    
    Returns:
        Dictionary with student info or None if creation failed
    """
    # Extract student name from "Name" column
    student_name = None
    for col in row_data.index:
        col_lower = str(col).lower().strip()
        if col_lower == 'name':
            val = row_data[col]
            if pd.notna(val):
                student_name = str(val).strip()
                if student_name:
                    break
    
    if not student_name:
        return None
    
    # Split student name
    name_parts = [p.strip() for p in student_name.split() if p.strip()]
    if len(name_parts) < 1:
        return None
    
    first_name = name_parts[0]
    last_name = ' '.join(name_parts[1:]) if len(name_parts) > 1 else ''
    
    # Extract age
    age_text = None
    age_years = None
    for col in row_data.index:
        col_lower = str(col).lower().strip()
        if col_lower == 'age':
            val = row_data[col]
            if pd.notna(val):
                age_text = str(val).strip()
                try:
                    age_years = float(val)
                except:
                    # Try to parse age text - simple numeric extraction
                    import re
                    match = re.search(r'(\d+(?:\.\d+)?)', age_text)
                    if match:
                        age_years = float(match.group(1))
                    else:
                        age_years = None
                break
    
    # Extract program interest from "Class" column
    program_interest = None
    for col in row_data.index:
        col_lower = str(col).lower().strip()
        if col_lower == 'class':
            val = row_data[col]
            if pd.notna(val):
                program_interest = str(val).strip()
                break
    
    # Create/update student
    student_id = upsert_student({
        'parentId': parent_id,
        'firstName': first_name,
        'lastName': last_name,
        'ageText': age_text or '',
        'ageYears': age_years,
        'programInterest': program_interest or ''
    })
    
    return {
        'student_id': student_id,
        'name': student_name
    }


def create_subscription_from_excel_row(row_data, student_id, parent_status):
    """
    Create a subscription from Excel row data
    
    Args:
        row_data: Pandas Series with row data
        student_id: Student ID to associate subscription with
        parent_status: Parent's status (to determine pipeline_stage)
    
    Returns:
        subscription_id or None if creation failed
    """
    # Extract Class (program/service info)
    class_info = None
    for col in row_data.index:
        col_lower = str(col).lower().strip()
        if col_lower == 'class':
            val = row_data[col]
            if pd.notna(val):
                class_info = str(val).strip()
                break
    
    if not class_info:
        return None
    
    # Extract Status
    excel_status = None
    for col in row_data.index:
        col_lower = str(col).lower().strip()
        if col_lower == 'status':
            val = row_data[col]
            if pd.notna(val):
                excel_status = str(val).strip().lower()
                break
    
    # Parse instrument from Class
    instrument = None
    class_lower = class_info.lower()
    if 'piano' in class_lower:
        instrument = 'piano'
    elif 'drum' in class_lower or 'batterie' in class_lower:
        instrument = 'drum'
    elif 'guitar' in class_lower or 'guitare' in class_lower:
        instrument = 'guitar'
    elif 'violin' in class_lower or 'violon' in class_lower:
        instrument = 'violin'
    elif 'voice' in class_lower or 'chant' in class_lower or 'singing' in class_lower:
        instrument = 'voice'
    else:
        instrument = 'piano'  # Default
    
    # Extract duration from Class (look for "30 mins", "60 mins", etc.)
    duration_min = None
    import re
    duration_match = re.search(r'(\d+)\s*(?:min|mins|minute|minutes)', class_lower)
    if duration_match:
        duration_min = int(duration_match.group(1))
    else:
        # Default to 60 minutes if not specified (changed from 30)
        duration_min = 60
    
    # Determine if trial
    is_trial = 'trial' in class_lower or 'essai' in class_lower
    
    # Determine if semi-private
    is_semi_private = 'semi private' in class_lower or 'semi-private' in class_lower or 'semi privé' in class_lower
    
    # Determine pipeline_stage based on parent status and Excel status
    if parent_status.lower() in ['stopped', 'lost']:
        pipeline_stage = parent_status.lower()
    elif excel_status == 'active':
        pipeline_stage = 'active'
    elif excel_status == 'inactive':
        pipeline_stage = 'stopped'
    elif excel_status == 'lost':
        pipeline_stage = 'lost'
    elif is_trial:
        pipeline_stage = 'trial_scheduled'
    else:
        pipeline_stage = 'active' if excel_status == 'active' else 'lead'
    
    # Create service_code - always include duration when we have it
    if is_trial:
        service_code = f"trial_{instrument}_{duration_min}"
    elif is_semi_private:
        service_code = f"{instrument}_semi_private_{duration_min}"
    else:
        # Use duration in service_code instead of "_unknown"
        service_code = f"{instrument}_{duration_min}"
    
    subscription_key = f"{student_id}::{service_code}"
    
    # Check if subscription already exists for this student with same service_code
    # This prevents duplicates when re-running the import
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT subscription_id FROM subscriptions 
        WHERE student_id = ? AND service_code = ?
    ''', (student_id, service_code))
    existing = cursor.fetchone()
    conn.close()
    
    if existing:
        # Subscription already exists, return existing ID
        return existing[0]
    
    # Extract source info
    source_form_name = class_info
    source_submission_date = None
    for col in row_data.index:
        col_lower = str(col).lower().strip()
        if col_lower in ['date added', 'date_added', 'submission_date']:
            val = row_data[col]
            if pd.notna(val):
                try:
                    # Try to convert Excel date to string
                    if isinstance(val, (int, float)):
                        from datetime import datetime, timedelta
                        excel_epoch = datetime(1899, 12, 30)
                        date = excel_epoch + timedelta(days=val)
                        source_submission_date = date.strftime('%Y-%m-%d')
                    else:
                        source_submission_date = str(val)
                except:
                    source_submission_date = str(val)
                break
    
    # Build notes with semi-private info if applicable
    notes_parts = [f"Imported from Excel - Status: {excel_status or 'N/A'}"]
    if is_semi_private:
        notes_parts.append("Semi-private class")
    notes = " | ".join(notes_parts)
    
    # Create subscription
    subscription_id = upsert_subscription({
        'studentId': student_id,
        'subscriptionKey': subscription_key,
        'serviceCode': service_code,
        'instrument': instrument,
        'durationMin': duration_min,
        'isTrial': is_trial,
        'pipelineStage': pipeline_stage,
        'sourceFormName': source_form_name,
        'sourceSubmissionDate': source_submission_date or '',
        'sourceIntakeId': '',  # No intake ID for Excel imports
        'notes': notes
    })
    
    return subscription_id


def update_parent_from_excel_row(parent_id, row_data):
    """
    Update parent record with data from Excel row
    Only updates fields that are present in Excel and not empty
    """
    conn = get_connection()
    cursor = conn.cursor()
    
    updates = {}
    timestamp = get_current_timestamp()
    
    # Map Excel columns to our schema (case-insensitive)
    column_mappings = {
        'first_name': ['first_name', 'first name', 'firstname', 'fname'],
        'last_name': ['last_name', 'last name', 'lastname', 'lname', 'surname'],
        'primary_email': ['email', 'primary_email', 'e-mail', 'e_mail', 'email_address'],
        'primary_phone_e164': ['phone', 'primary_phone_e164', 'phone_e164', 'number', 'tel', 'telephone', 'mobile', 'cell'],
        'language': ['language', 'lang', 'preferred_language'],
        'postal_code': ['postal_code', 'postal code', 'zip', 'zipcode', 'postcode'],
        'preferred_channel': ['preferred_channel', 'preferred', 'preferred channel', 'channel', 'contact_method'],
        'status': ['status', 'client_status', 'state', 'client_state', 'stage']
    }
    
    # Also handle "Parent" column - split into first/last name
    if 'parent' in [str(k).lower().strip() for k in row_data.keys()]:
        parent_col = None
        for col in row_data.keys():
            if str(col).lower().strip() == 'parent':
                parent_col = col
                break
        if parent_col and pd.notna(row_data.get(parent_col)):
            parent_name = str(row_data[parent_col]).strip()
            if parent_name:
                name_parts = [p.strip() for p in parent_name.split() if p.strip()]
                if len(name_parts) >= 2:
                    # First name is first part, last name is rest
                    if 'first_name' not in updates:
                        updates['first_name'] = name_parts[0]
                    if 'last_name' not in updates:
                        updates['last_name'] = ' '.join(name_parts[1:])
                elif len(name_parts) == 1:
                    if 'first_name' not in updates:
                        updates['first_name'] = name_parts[0]
    
    # Convert row to dict with lowercase keys for matching
    row_dict = {str(k).lower().strip(): v for k, v in row_data.items() if pd.notna(v)}
    
    # Handle "Parent" column - split into first/last name
    if 'parent' in row_dict:
        parent_name = str(row_dict['parent']).strip()
        if parent_name and parent_name.lower() not in ['nan', 'none', '']:
            name_parts = [p.strip() for p in parent_name.split() if p.strip()]
            if len(name_parts) >= 2:
                # First name is first part, last name is rest
                updates['first_name'] = name_parts[0]
                updates['last_name'] = ' '.join(name_parts[1:])
            elif len(name_parts) == 1:
                updates['first_name'] = name_parts[0]
    
    # Find matching columns
    for db_field, possible_names in column_mappings.items():
        # Skip if we already set it from Parent column
        if db_field in ['first_name', 'last_name'] and db_field in updates:
            continue
            
        for excel_col in row_dict.keys():
            if excel_col in [n.lower() for n in possible_names]:
                value = str(row_dict[excel_col]).strip()
                if value and value.lower() not in ['nan', 'none', '']:
                    # Normalize phone and email
                    if db_field == 'primary_phone_e164':
                        value = normalize_phone_e164(value)
                        if not value:
                            continue
                    elif db_field == 'primary_email':
                        value = normalize_email(value)
                        if not value:
                            continue
                    elif db_field == 'status':
                        # Map Excel status values to database statuses
                        status_val = value.lower()
                        if 'active' in status_val:
                            value = 'active'
                        elif 'trial' in status_val or 'scheduled' in status_val or 'post-free trial' in status_val:
                            value = 'trial_scheduled'
                        elif 'inactive' in status_val:
                            value = 'stopped'  # Inactive should map to stopped
                        elif 'lost' in status_val:
                            value = 'lost'
                        elif 'stopped' in status_val:
                            value = 'stopped'
                        elif 'new' in status_val or 'lead' in status_val:
                            value = 'new'
                        else:
                            # Keep original value if no mapping found
                            pass
                    
                    updates[db_field] = value
                break
    
    # Build update query
    if not updates:
        conn.close()
        return False
    
    # Don't update status if it's more advanced than what we have
    # (e.g., don't downgrade from 'trial_scheduled' to 'new')
    # But allow updates to 'stopped' or 'lost' regardless of current status
    # IMPORTANT: Don't upgrade to 'active' if current status is more advanced (like 'trial_scheduled')
    if 'status' in updates:
        cursor.execute('SELECT status FROM parents WHERE parent_id = ?', (parent_id,))
        current_status = cursor.fetchone()
        if current_status:
            current = current_status[0].lower()
            new_status = updates['status'].lower()
            
            # Always allow updates to stopped or lost (these are terminal states)
            if new_status in ['stopped', 'lost']:
                # Allow the update
                pass
            elif new_status == 'active':
                # Only update to active if current status is 'new' or 'trial_scheduled'
                # Don't update if already 'active' or if current is more advanced
                if current in ['new', 'trial_scheduled']:
                    # Allow update to active
                    pass
                else:
                    # Don't change status (already active or more advanced)
                    del updates['status']
            else:
                # Status hierarchy: new < trial_scheduled < active
                status_hierarchy = {'new': 0, 'trial_scheduled': 1, 'active': 2}
                current_level = status_hierarchy.get(current, -1)
                new_level = status_hierarchy.get(new_status, -1)
                if new_level < current_level:
                    # Don't downgrade status (unless it's stopped/lost)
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


def import_excel_data(excel_file='Clients.xlsx'):
    """
    Import old client data from Excel file and update existing records
    
    Args:
        excel_file: Path to the Excel file
    """
    print("=" * 60)
    print(f"Importing old data from Excel file: {excel_file}")
    print("=" * 60)
    
    # Check if file exists
    if not os.path.exists(excel_file):
        print(f"❌ File not found: {excel_file}")
        return
    
    # Initialize database
    init_database()
    
    # Read Excel file
    try:
        print(f"Reading Excel file...")
        df = pd.read_excel(excel_file)
        print(f"✓ Found {len(df)} rows in Excel file")
        print(f"✓ Columns: {', '.join(df.columns[:10].tolist())}{'...' if len(df.columns) > 10 else ''}\n")
    except Exception as e:
        print(f"❌ Error reading Excel file: {e}")
        print("\nMake sure you have 'pandas' and 'openpyxl' installed:")
        print("  pip install pandas openpyxl")
        return
    
    # Process each row
    updated_count = 0
    created_count = 0
    not_found_count = 0
    error_count = 0
    
    for i, row in df.iterrows():
        # Extract phone and email for matching
        phone = None
        email = None
        
        # Try to find phone in various column names
        for col in df.columns:
            col_lower = str(col).lower().strip()
            if col_lower in ['phone', 'number', 'tel', 'phone_e164', 'primary_phone_e164', 'telephone', 'mobile', 'cell']:
                val = row[col]
                if pd.notna(val):
                    phone = str(val).strip()
                    if phone:
                        break
        
        # Try to find email in various column names
        for col in df.columns:
            col_lower = str(col).lower().strip()
            if col_lower in ['email', 'e-mail', 'primary_email', 'e_mail', 'email_address']:
                val = row[col]
                if pd.notna(val):
                    email = str(val).strip()
                    if email:
                        break
        
        # Try to find parent name (for name-based matching)
        parent_name = None
        for col in df.columns:
            col_lower = str(col).lower().strip()
            if col_lower in ['parent', 'parent_name', 'client', 'client_name']:
                val = row[col]
                if pd.notna(val):
                    parent_name = str(val).strip()
                    if parent_name and parent_name.lower() not in ['nan', 'none', '']:
                        break
        
        # If no parent name found, try to infer from student name
        # (some rows might have student name but parent might be in a different format)
        if not parent_name:
            # Check if Name column might contain parent info in some rows
            if 'Name' in df.columns:
                name_val = row.get('Name', '')
                if pd.notna(name_val):
                    name_str = str(name_val).strip()
                    # Sometimes the Name column might actually be the parent name
                    # We'll try matching it, but only if we can't find a parent column
                    # For now, we'll skip rows without explicit Parent column
                    pass
        
        # Normalize
        phone_e164 = normalize_phone_e164(phone) if phone else None
        email_norm = normalize_email(email) if email else None
        
        # Find existing parent
        existing = None
        
        # First try phone/email match
        if phone_e164 or email_norm:
            existing = find_parent_by_phone_or_email(phone_e164, email_norm)
        
        # If no match and we have a parent name, try name-based matching
        if not existing and parent_name:
            existing = find_parent_by_name(parent_name)
        
        if not existing:
            # Create new parent if we have at least a name
            if parent_name:
                try:
                    # Create new parent from Excel data
                    new_parent_id = create_parent_from_excel_row(row, parent_name)
                    if new_parent_id:
                        name = parent_name
                        print(f"✓ Row {i + 2}: Created new parent {name} ({new_parent_id[:8]}...)")
                        created_count += 1
                        
                        # Now create student for this new parent
                        try:
                            student_result = create_or_update_student_from_excel_row(row, new_parent_id)
                            if student_result:
                                student_name = student_result.get('name', 'Unknown')
                                student_id = student_result.get('student_id')
                                print(f"  → Student: {student_name}")
                                
                                # Create subscription for this student
                                try:
                                    # Get parent status
                                    conn = get_connection()
                                    cursor = conn.cursor()
                                    cursor.execute('SELECT status FROM parents WHERE parent_id = ?', (new_parent_id,))
                                    parent_status_row = cursor.fetchone()
                                    parent_status = parent_status_row[0] if parent_status_row else 'new'
                                    conn.close()
                                    
                                    subscription_id = create_subscription_from_excel_row(row, student_id, parent_status)
                                    if subscription_id:
                                        print(f"    → Subscription created")
                                except Exception as e:
                                    print(f"    ⚠ Could not create subscription: {e}")
                        except Exception as e:
                            print(f"  ⚠ Could not create/update student: {e}")
                    else:
                        print(f"⚠ Row {i + 2}: Could not create parent ({parent_name})")
                        not_found_count += 1
                except Exception as e:
                    print(f"✗ Row {i + 2}: Error creating parent - {e}")
                    error_count += 1
            else:
                parent_info = phone_e164 or email_norm or 'N/A'
                print(f"⚠ Row {i + 2}: No matching parent found and no name to create ({parent_info})")
                not_found_count += 1
            continue
        
        # Update parent with Excel data
        try:
            updated = update_parent_from_excel_row(existing['parent_id'], row)
            name = f"{existing.get('first_name', '')} {existing.get('last_name', '')}".strip()
            if updated:
                print(f"✓ Row {i + 2}: Updated parent {name} ({existing['parent_id'][:8]}...)")
                updated_count += 1
            else:
                print(f"✓ Row {i + 2}: Parent {name} ({existing['parent_id'][:8]}...)")
            
            # Now create/update student (always try, even if parent wasn't updated)
            try:
                student_result = create_or_update_student_from_excel_row(row, existing['parent_id'])
                if student_result:
                    student_name = student_result.get('name', 'Unknown')
                    student_id = student_result.get('student_id')
                    print(f"  → Student: {student_name}")
                    
                    # Create subscription for this student
                    try:
                        subscription_id = create_subscription_from_excel_row(row, student_id, existing.get('status', 'new'))
                        if subscription_id:
                            print(f"    → Subscription created")
                    except Exception as e:
                        print(f"    ⚠ Could not create subscription: {e}")
            except Exception as e:
                print(f"  ⚠ Could not create/update student: {e}")
        except Exception as e:
            print(f"✗ Row {i + 2}: Error updating - {e}")
            error_count += 1
    
    print("\n" + "=" * 60)
    print("Import Summary:")
    print(f"  ✓ Updated: {updated_count}")
    print(f"  ✓ Created: {created_count}")
    print(f"  ⚠ Not found: {not_found_count}")
    print(f"  ✗ Errors: {error_count}")
    print("=" * 60)
    
    # Show summary of not found rows
    if not_found_count > 0:
        print(f"\nNote: {not_found_count} rows were skipped because they don't have parent information.")
        print("These are likely inactive/lost student records without parent data.")


if __name__ == '__main__':
    import sys
    
    excel_file = 'Clients.xlsx'
    
    # Allow file name to be passed as argument
    if len(sys.argv) > 1:
        excel_file = sys.argv[1]
    
    import_excel_data(excel_file)

