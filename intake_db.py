"""
Parent deduplication and upsert logic using SQLite
"""

from database import get_connection
from util import normalize_phone_e164, normalize_email, get_current_timestamp, generate_uuid


def find_existing_parent(phone_e164, email):
    """
    Find existing parent by phone or email
    
    Args:
        phone_e164: Normalized phone in E.164 format
        email: Normalized email
    
    Returns:
        Parent dictionary or None if not found
    """
    conn = get_connection()
    cursor = conn.cursor()
    
    # Match by phone (E.164)
    if phone_e164:
        cursor.execute('''
            SELECT * FROM parents 
            WHERE primary_phone_e164 = ?
        ''', (phone_e164,))
        row = cursor.fetchone()
        if row:
            conn.close()
            return dict(row)
    
    # Match by email
    if email:
        cursor.execute('''
            SELECT * FROM parents 
            WHERE primary_email = ?
        ''', (email,))
        row = cursor.fetchone()
        if row:
            conn.close()
            return dict(row)
    
    conn.close()
    return None


def upsert_parent(parent_data):
    """
    Upsert a parent record
    
    Args:
        parent_data: Dictionary with parent data
    
    Returns:
        parent_id string
    """
    phone_e164 = normalize_phone_e164(parent_data.get('phone', ''))
    email = normalize_email(parent_data.get('email', ''))
    
    # Find existing parent
    existing = find_existing_parent(phone_e164, email)
    
    now = get_current_timestamp()
    conn = get_connection()
    cursor = conn.cursor()
    
    if existing:
        # Update existing parent
        parent_id = existing['parent_id']
        cursor.execute('''
            UPDATE parents SET
                primary_phone_e164 = COALESCE(?, primary_phone_e164),
                primary_email = COALESCE(?, primary_email),
                first_name = COALESCE(?, first_name),
                last_name = COALESCE(?, last_name),
                preferred_channel = COALESCE(?, preferred_channel),
                language = COALESCE(?, language),
                postal_code = COALESCE(?, postal_code),
                updated_at = ?
            WHERE parent_id = ?
        ''', (
            phone_e164 or None,
            email or None,
            parent_data.get('firstName') or None,
            parent_data.get('lastName') or None,
            parent_data.get('preferredChannel') or None,
            parent_data.get('language') or None,
            parent_data.get('postalCode') or None,
            now,
            parent_id
        ))
    else:
        # Create new parent
        parent_id = generate_uuid()
        cursor.execute('''
            INSERT INTO parents (
                parent_id, primary_phone_e164, primary_email, first_name, last_name,
                preferred_channel, language, postal_code, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
        ''', (
            parent_id,
            phone_e164 or None,
            email or None,
            parent_data.get('firstName', ''),
            parent_data.get('lastName', ''),
            parent_data.get('preferredChannel', ''),
            parent_data.get('language', ''),
            parent_data.get('postalCode', ''),
            now,
            now
        ))
    
    conn.commit()
    conn.close()
    return parent_id

